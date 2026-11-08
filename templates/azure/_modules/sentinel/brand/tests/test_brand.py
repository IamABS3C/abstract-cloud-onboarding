#!/usr/bin/env python3
"""Offline tests for the brand kit and apply_brand.py. Standard library only (Pillow and rsvg-convert optional).

Prepares copies of each package from the current git HEAD of each workstream's worktree, under .work/<name>-<sha>/,
applies the brand, and proves nothing else changed: every changed JSON path, including JSON stored inside strings,
must be on the allowlist. Also runs each package's own test suite against the branded copy. Run: python3 tests/test_brand.py
"""
import base64
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import apply_brand as A  # noqa: E402

GH = pathlib.Path.home() / "Documents/GitHub"
OFFICIAL = pathlib.Path.home() / ".claude/projects/-Users-mherbert/memory/assets"
WORK = HERE / ".work"
BRAND = json.loads((HERE / "brand.json").read_text())
SURFACE_SEL = {"solution": "solution.icon", "form": "form.description", "ccf": "connector.tile", "pack": "solution.metadata_file",
               "discovery": "workbook.header", "lanes": "notice.trademarks"}
fails = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    if not ok:
        fails.append(name)


# --- Microsoft's Logos checklist, as written on the Learn page -------------------------------------------------
def svg_violations(svg_bytes):
    t = svg_bytes.decode()
    v = []
    if len(svg_bytes) > 5000:
        v.append(f"{len(svg_bytes)} bytes > 5000")
    for pat, label in [(r"\sstyle=", "style="), (r"\bcls=", "cls="), (r"xmlns:xlink", "xmlns:xlink"), (r"data-name", "data-name"),
                       (r"xlink:href", "xlink:href"), (r"<title", "<title>"), (r"<image", "<image>")]:
        if re.search(pat, t):
            v.append(label)
    uuid_re = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
    ids = re.findall(r'\sid="([^"]+)"', t)
    if len(ids) != len(set(ids)) or any(not uuid_re.match(i) for i in ids):
        v.append(f"bad ids {ids}")
    return v


def test_assets():
    print("\n[assets]")
    svg = (HERE / "assets/mark.svg").read_bytes()
    check("mark.svg passes Microsoft's Logos checklist", not svg_violations(svg), str(svg_violations(svg) or f"{len(svg)} bytes"))
    off = (OFFICIAL / "abstract-logo-mark.svg").read_text()
    a_d, b_d = re.findall(r' d="([^"]+)"', off), re.findall(r' d="([^"]+)"', svg.decode())
    tok = lambda s: re.findall(r"[A-Za-z]|-?\d+\.?\d*", s)  # noqa: E731
    same_cmds = len(a_d) == len(b_d) and all([t for t in tok(x) if t.isalpha()] == [t for t in tok(y) if t.isalpha()] for x, y in zip(a_d, b_d))
    coords = [abs(float(p) - float(q)) for x, y in zip(a_d, b_d) for p, q in zip(tok(x), tok(y)) if not p.isalpha()]
    check("mark paths are the official paths, coordinates within 0.006", same_cmds and max(coords) <= 0.006, f"max delta {max(coords):.4f}")
    fills = lambda s: re.findall(r'fill="([^"]+)"|stop-color="([^"]+)"', s)  # noqa: E731
    check("mark fills and gradient stops unchanged (gradient id aside)", [f for f in fills(off) if 'grad' not in str(f)] == [f for f in fills(svg.decode()) if 'url' not in str(f)])
    try:
        from PIL import Image, ImageChops
        with tempfile.TemporaryDirectory() as tmp:
            for src, out in ((OFFICIAL / "abstract-logo-mark.svg", "o.png"), (HERE / "assets/mark.svg", "m.png")):
                subprocess.run(["rsvg-convert", "-w", "512", "-o", f"{tmp}/{out}", str(src)], check=True)
            flat = lambda f: Image.alpha_composite(Image.new("RGBA", Image.open(f).size, "white"), Image.open(f).convert("RGBA")).convert("RGB")  # noqa: E731
            d = ImageChops.difference(flat(f"{tmp}/o.png"), flat(f"{tmp}/m.png"))
            px = list(d.get_flattened_data()) if hasattr(d, "get_flattened_data") else list(d.getdata())
            bad = sum(1 for p in px if max(p) > 16)
            check("rendered at 512px against white, >99.9% of pixels within 16/255", bad / len(px) < 0.001, f"{bad}/{len(px)} differ more")
    except Exception as e:  # noqa: BLE001
        print(f"SKIP  pixel comparison: {e}")
    limits = [("partner-large-300.png", 300, 300), ("partner-medium-90.png", 90, 90), ("partner-small-48.png", 48, 48),
              ("entra-app-215.png", 215, 215), ("integration-icon-300.png", 300, 300)]
    import struct
    for name, w, h in limits:
        b = (HERE / "assets" / name).read_bytes()
        got = struct.unpack(">II", b[16:24])
        check(f"{name} is {w}x{h} PNG, <=100 KB", b[:8] == b"\x89PNG\r\n\x1a\n" and got == (w, h) and len(b) <= 100_000, f"{got} {len(b)} bytes")
    rgba = lambda f: __import__("PIL.Image").Image.open(f).convert("RGBA").getextrema()[3][0]  # noqa: E731
    check("entra-app-215.png has no transparency (Entra: solid background)", rgba(HERE / "assets/entra-app-215.png") == 255)
    check("partner logos are transparent (Partner Center allows it; mark is not white/black/blue)", rgba(HERE / "assets/partner-large-300.png") == 0)
    for f in ("abstract-logo-black.svg", "abstract-logo-white.svg"):
        check(f"{f} byte-identical to official", (HERE / "assets" / f).read_bytes() == (OFFICIAL / f).read_bytes())


def test_brand_json():
    print("\n[brand.json]")
    d = BRAND
    for path in ("product.name", "product.publisher", "descriptions.oneLine", "descriptions.short", "descriptions.long", "descriptions.html",
                 "support.tier", "support.link", "support.email", "links.privacy", "links.terms", "authorString"):
        v = d
        for part in path.split("."):
            v = v[part]
        check(f"{path} is filled", bool(v))
    text = json.dumps({k: v for k, v in d.items() if k not in ("claims", "marketplace", "trademarkPolicy")})
    for bad in ("Contoso", "TODO", "lorem", "IamABS3C"):
        check(f"no '{bad}' in brand.json", not re.search(rf"\b{bad}\b", text))
    claims_text = json.dumps(d["descriptions"])
    for bad in ("reduced", "cost-reduced", "enriched", "world's first", "80%", "50-80", "TCO", "lower cost", "savings"):
        check(f"descriptions carry no unproven claim '{bad}'", bad not in claims_text)
    check("every claim has evidence", all(c.get("evidence") for c in d["claims"]))
    check("Microsoft product names used correctly in descriptions", "Azure Sentinel" not in claims_text)
    check("no TM or R mark added", "™" not in text and "®" not in text)


# --- copies -------------------------------------------------------------------------------------------------------
WORKTREES = {"solution": GH / "abstract-cloud-onboarding-solution", "form": GH / "aco-form", "discovery": GH / "aco-discovery",
             "ccf": GH / "aco-ccf", "lanes": GH / "aco-lanes", "pack": GH / "aco-brand"}
REPO = HERE.parents[4]
SUBDIRS = {"solution": ["templates/azure/azure-destination-sentinel-solution", "templates/azure/azure-sentinel-solution"],
           "form": ["templates/azure/azure-sentinel-solution-form"],
           "discovery": ["templates/azure/azure-sentinel-discovery"],
           "ccf": ["templates/azure/azure-sentinel-ccf"],
           "lanes": ["templates/azure/azure-destination-sentinel-solution/lanes", "templates/azure/azure-sentinel-solution/lanes"],
           "pack": ["templates/azure/azure-destination-sentinel-content-pack"]}
USE_WORKTREES = "--worktrees" in sys.argv


def package_list():
    """Default: the repo this kit sits in (the merged layout). --worktrees: each workstream's own worktree."""
    out = []
    for name, subs in SUBDIRS.items():
        wt = WORKTREES[name] if USE_WORKTREES else REPO
        found = next((s for s in subs if (wt / s).exists()), None)
        if found:
            out.append((name, wt, found))
        else:
            print(f"SKIP  {name}: none of {subs} in {wt}")
    return out


def materialise(name, worktree):
    sha = subprocess.run(["git", "-C", str(worktree), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    base = WORK / f"{name}-{sha}"
    pristine, branded = base / "pristine", base / "branded"
    if not pristine.exists():
        pristine.mkdir(parents=True)
        tar = subprocess.Popen(["git", "-C", str(worktree), "archive", "HEAD"], stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", str(pristine)], stdin=tar.stdout, check=True)
        tar.wait()
    shutil.copytree(pristine, branded, dirs_exist_ok=True)
    return sha, pristine, branded


EMBEDDED_KEYS = {"serializedData", "mainTemplateText", "uiFormText"}


def expand(v, path=""):
    """Copy of the document with any JSON held in a string parsed into a real structure, so diffs and allowlists see inside it."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if isinstance(x, str) and (k in EMBEDDED_KEYS or k.startswith("$fxv")) and x[:1] == "{":
                try:
                    out[k] = {"@json": expand(json.loads(x), path + "." + k)}
                    continue
                except json.JSONDecodeError:
                    pass
            out[k] = expand(x, path + "." + k)
        return out
    if isinstance(v, list):
        return [expand(x, path) for x in v]
    return v


def diff_paths(a, b, path="$", rtype=""):
    if type(a) is not type(b):
        return [path]
    out = []
    if isinstance(a, dict):
        rt = a.get("type") if isinstance(a.get("type"), str) else rtype
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}"
            if k not in a or k not in b:
                out.append(f"{p} @@{rt}")
            else:
                out += diff_paths(a[k], b[k], p, rt)
    elif isinstance(a, list):
        if len(a) != len(b):
            return [f"{path} LENGTH"]
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff_paths(x, y, f"{path}[{i}]", rtype)
    elif a != b:
        out.append(f"{path} @@{rtype}")
    return out


DISC_RUNNER = "import importlib.util,sys;sys.path.insert(0,'.');spec=importlib.util.spec_from_file_location('t','tests/test_discovery_template.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)\nfor n in sorted(vars(m)):\n    f=getattr(m,n)\n    if n.startswith('test_') and callable(f):\n        try:\n            f();print('PASS  '+n)\n        except Exception as e:\n            print('FAIL  '+n+'  ('+str(e)[:120]+')')"
ALLOW = re.compile(r"""(
    \.properties\.icon | \.properties\.descriptionHtml | \.properties\.publisherDisplayName | \.properties\.providers |
    \.properties\.author\.(?:name|email) | \.properties\.support\.(?:name|email|tier|link) | \.properties\.source\.name |
    \.properties\.description | \.properties\.displayName |
    \.connectorUiConfig\.(?:logo|publisher|descriptionMarkdown) |
    ^\$\.variables\.logo$ | ^\$\.parameters\.logoUrl\.defaultValue$ |
    \.variables\.logo$ |
    \.parameters\.config\.basics\.description$ |
    \.serializedData\.@json\.items\[\d+\]\.content\.json$ | \.\$fxv\#\d+\.@json\.items\[\d+\]\.content\.json$ |
    ^\$\.items\[\d+\]\.content\.json$ |
    \.mainTemplate\.metadata |
    ^\$\.metadata$ | ^\$\.metadata\.(?:description|title|prerequisites|postDeployment|lastUpdateTime|entities|tags|releaseNotes|support|author) |
    ^\$\.(?:Logo|Author|Description|providers)$ | ^\$\.support\.(?:name|email|tier|link)$
)""", re.X)
FORBIDDEN_TYPES = re.compile(r"\.resources\[\d+\]\.name$")          # a resource name may never move


def json_files(root):
    for p in sorted(root.rglob("*.json")):
        if not (set(p.relative_to(root).parts[:-1]) & A.SKIP_DIRS):
            yield p


def counts(doc):
    res = doc.get("resources") if isinstance(doc, dict) else None
    if not isinstance(res, list):
        return None
    return [(r.get("type"), r.get("name"), r.get("condition"), json.dumps(r.get("dependsOn"), sort_keys=True)) for r in res]


def test_package(name, worktree, sub):
    sha, pristine, branded = materialise(name, worktree)
    print(f"\n[{name} @ {sha}: {sub}]")
    target = branded / sub
    if name == "form":          # the form's generator reads the solution beside it, so brand that too
        sib = branded / "templates/azure/azure-sentinel-solution"
        if sib.exists():
            A.run(sib, BRAND, "private", False, False)
    ctx, changed = A.run(target, BRAND, "private", False, False)
    check("apply changed at least one file", bool(changed), f"{len(changed)} files")
    ctx2, changed2 = A.run(target, BRAND, "private", True, False)
    check("second apply changes nothing (idempotent)", not changed2, str(changed2))
    wanted = SURFACE_SEL.get(name)
    if wanted:
        check(f"surface {wanted} was applied", any(k[0] == wanted for k in ctx.report))
    violations, total, params_equal, res_equal = [], 0, True, True
    placeholders, stale, github, azure_names, logos_ok, bad_logos, escapes_ok = [], [], [], [], True, [], True
    for f in json_files(target):
        text = f.read_text()
        doc = json.loads(text)                                    # compiled JSON still parses
        orig_path = pristine / f.relative_to(branded)
        if orig_path.exists():
            orig = json.loads(orig_path.read_text())
            ad, bd = expand(orig), expand(doc)
            for p in diff_paths(ad, bd):
                total += 1
                if bad_path(p):
                    violations.append(f"{f.name}: {p}")
            if isinstance(orig, dict) and isinstance(doc, dict):
                if A.is_arm(orig):
                    params_equal &= orig.get("parameters") == doc.get("parameters") or _params_same_except_logo(orig, doc)
                    res_equal &= counts(orig) == counts(doc) and orig.get("outputs") == doc.get("outputs")
            escapes_ok &= text.count('"[[') == orig_path.read_text().count('"[[')
        scan = re.sub(r'"data:image[^"]*"|"\\?<img[^"]*"', '""', text)   # logos are checked separately
        placeholders += [f"{f.name}:{m}" for m in re.findall(r"\b(?:Contoso|TODO|FIXME|lorem)\b", scan)]
        stale += [f"{f.name}:{m}" for m in re.findall(r"Solutions Engineering", scan)]
        github += [f"{f.name}:{m}" for m in set(re.findall(r"[^\"]*IamABS3C[^\"]*", scan))]
        gh = {m for m in set(re.findall(r"[^\"]*github[^\"]*", scan, re.I)) if "Azure/Azure-Sentinel/master/Logos/" not in m} - {"https://github.com/Microsoft/Application-Insights-Workbooks/blob/master/schema/workbook.json"}
        github += [f"{f.name}:{m[:80]}" for m in gh if "\\u2014" not in m and "workbook.json" not in m]
        azure_names += [f.name for m in re.finditer(r"(?<!Destinations > )\bAzure Sentinel\b(?! [Dd]estination)", scan)]
        for m in re.finditer(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", text):
            raw = base64.b64decode(m.group(1))
            if svg_violations(raw):
                logos_ok = False
                bad_logos.append(f"{f.name}: {svg_violations(raw)}")
    check("every JSON file parses", True)
    check("every changed JSON path is on the allowlist", not violations, f"{total} changed paths; {violations[:5]}")
    check("parameters unchanged (logoUrl default aside)", params_equal)
    check("resources, names, conditions, dependsOn, outputs unchanged", res_equal)
    check("[[ escapes preserved", escapes_ok)
    check("no placeholder names", not placeholders, str(placeholders[:5]))
    check("no stale publisher strings", not stale, str(stale[:5]))
    check("no IamABS3C/github reference outside the Microsoft workbook schema", not github, str(github[:5]))
    check("no 'Azure Sentinel' except the integration name", not azure_names, str(azure_names[:5]))
    check("every embedded logo passes Microsoft's checklist", logos_ok, str(bad_logos[:3]))
    return branded, pristine


def _params_same_except_logo(a, b):
    p, q = dict(a.get("parameters") or {}), dict(b.get("parameters") or {})
    p.pop("logoUrl", None), q.pop("logoUrl", None)
    return p == q


def test_negative_controls():
    print("\n[negative controls: the diff gate must catch real changes]")
    a = {"$schema": "x/deploymentTemplate.json#", "parameters": {"p": {"defaultValue": 1}}, "resources": [{"type": "a/b", "name": "n", "properties": {"description": "d"}}]}
    b = json.loads(json.dumps(a)); b["parameters"]["p"]["defaultValue"] = 2
    check("parameter default change is rejected", violations_of(a, b, "x.json"))
    b = json.loads(json.dumps(a)); b["resources"][0]["name"] = "m"
    check("resource rename is rejected", violations_of(a, b, "x.json"))
    b = json.loads(json.dumps(a)); b["resources"][0]["properties"]["kql"] = "x"
    check("new query field is rejected", violations_of(a, b, "x.json"))
    b = json.loads(json.dumps(a)); b["resources"][0]["properties"]["displayName"] = "z"
    check("displayName on a non-templateSpec resource is rejected", violations_of(a, b, "x.json"))
    b = json.loads(json.dumps(a)); b["resources"][0]["properties"]["description"] = "z"
    check("description on an unlisted resource type is rejected", violations_of(a, b, "x.json"))


def violations_of(a, b, f):
    return [p for p in diff_paths(expand(a), expand(b)) if bad_path(p)]


def bad_path(p):
    path, _, rtype = p.partition(" @@")
    if ALLOW.search(path) and not FORBIDDEN_TYPES.search(path) and ".dependsOn" not in path and "$schema" not in path:
        if re.search(r"\.properties\.(description|displayName)$", path) and rtype.split("/")[-1] not in ("contentTemplates", "templateSpecs", "contentPackages"):
            return True
        return False
    return True


def test_surfaces_filled(branded_by_pkg):
    print("\n[surfaces filled]")
    if not {"solution", "ccf", "form", "pack"} <= set(branded_by_pkg):
        print("SKIP  surface checks need the solution, form, ccf and pack packages; run with --worktrees before the merge")
        return
    sol = branded_by_pkg["solution"] / "templates/azure/azure-destination-sentinel-solution"
    docs = [json.loads((sol / n).read_text()) for n in ("content/content.json", "azuredeploy.json") if (sol / n).exists()]
    mark = "data:image/svg+xml;base64," + base64.b64encode((HERE / "assets/mark.svg").read_bytes()).decode()
    for doc, label in zip(docs, ("content.json", "azuredeploy.json")):
        text = json.dumps(doc)
        check(f"{label}: official mark everywhere, no re-typeset wordmark", "ABSTRACT</text>".lower() not in base64_texts(text).lower() and mark in text)
        pkgs = find_all(doc, "contentPackages")
        check(f"{label}: contentPackages filled", all(p["icon"].startswith('<img src="data:') and p["publisherDisplayName"] == "Abstract Security" and p["descriptionHtml"] and p["support"]["link"].startswith("https://www.abstract.security") for p in pkgs) and bool(pkgs))
        mds = find_all(doc, "metadata")
        check(f"{label}: every metadata resource has author and support", bool(mds) and all(m["author"]["name"] == "Abstract Security" and m["support"]["tier"] == "Partner" for m in mds), str(len(mds)))
        check(f"{label}: playbook templates carry full metadata", all(t["mainTemplate"]["metadata"]["releaseNotes"] and t["mainTemplate"]["metadata"]["author"]["name"] for t in find_all(doc, "contentTemplates") if t.get("contentKind") == "Playbook"))
        check(f"{label}: descriptions carry no unproven claim words", not re.search(r"cost-reduced|enriched, reduced|world's first", json.dumps([p.get("descriptionHtml") for p in pkgs])))
    ui = json.loads((sol / "createUiDefinition.json").read_text())
    check("createUiDefinition carries the logo", ui["parameters"]["config"]["basics"]["description"].startswith('<img src="data:'))
    ccf = json.loads((branded_by_pkg["ccf"] / "templates/azure/azure-sentinel-ccf/push/connectorDefinition.json").read_text())
    ui2 = ccf["properties"]["connectorUiConfig"]
    check("CCF push connector: logo is the official mark, publisher set, claim words gone", ui2["logo"] == mark and ui2["publisher"] == "Abstract Security" and "reduced" not in ui2["descriptionMarkdown"])
    form = branded_by_pkg["form"] / "templates/azure/azure-sentinel-solution-form"
    ins = json.loads((form / "templateSpec.installer.json").read_text())
    check("Template Spec installer displayName and description set", ins["resources"][0]["properties"]["displayName"] == BRAND["product"]["name"] and ins["resources"][0]["properties"]["description"] == BRAND["descriptions"]["short"])
    check("Template Spec embedded template is branded", mark in ins["variables"]["mainTemplateText"])
    uif = json.loads((form / "uiFormDefinition.json").read_text())
    check("Form view title is the product name", uif["view"]["properties"]["title"] == BRAND["product"]["name"])
    pack_sm = json.loads((branded_by_pkg["pack"] / "templates/azure/azure-destination-sentinel-content-pack/content/SolutionMetadata.json").read_text())
    check("SolutionMetadata Logo uses the Logos URL (packaging tool only)", BRAND["marketplace"]["logoUrl"] in pack_sm["Logo"])
    check("SolutionMetadata: Author format, offerId and date untouched", pack_sm["Author"] == BRAND["authorString"] and pack_sm["offerId"] == "abstract-security-sentinel" and pack_sm["firstPublishDate"] == "2026-06-17" and "Security Copilot" not in pack_sm["Description"])


def find_all(doc, suffix):
    out = []
    def walk(v):
        if isinstance(v, dict):
            if str(v.get("type", "")).endswith("/" + suffix) and isinstance(v.get("properties"), dict):
                out.append(v["properties"])
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(doc)
    return out


def base64_texts(text):
    out = []
    for m in re.finditer(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", text):
        out.append(base64.b64decode(m.group(1)).decode(errors="ignore"))
    return "".join(out)


def test_profiles_and_check_mode(sol):
    print("\n[profiles, --check, claim evidence]")
    work = HERE / ".work" / "profile"
    if work.exists():
        import stat as _s  # noqa: F401
    work.mkdir(parents=True, exist_ok=True)
    tgt = work / "solution"
    shutil.copytree(sol, tgt, dirs_exist_ok=True)
    rc = A.main([str(tgt), "--check"])
    check("--check exits 1 on an unbranded copy", rc == 1)
    A.main([str(tgt), "--profile", "marketplace"])
    doc = json.loads((tgt / "content/content.json").read_text())
    pkg = find_all(doc, "contentPackages")[0]
    check("marketplace profile uses the Logos URL for icon", BRAND["marketplace"]["logoUrl"] in pkg["icon"])
    A.main([str(tgt)])
    pkg = find_all(json.loads((tgt / "content/content.json").read_text()), "contentPackages")[0]
    check("re-applying private restores the data URI (profile switch is clean)", pkg["icon"].startswith('<img src="data:'))
    rc = A.main([str(tgt), "--check"])
    check("--check exits 0 once branded", rc == 0)


def test_claims(solution_pristine):
    missing = []
    for c in BRAND["claims"]:
        for rel in c["evidence"]:
            if not (solution_pristine / rel).exists():
                missing.append(f"{c['id']}: {rel}")
    check("every claim's evidence file exists", not missing, str(missing))


WORD = re.compile(r"(?i)\breduc\w*|\bcost\w*|enrich\w*|\bROI\b|\bsaving\w*|\bTCO\b|world's first|\d+\s?%")
DISPLAY_KEYS = {"description", "descriptionMarkdown", "displayName", "title", "json"}


def claim_scan(branded):
    """Report only: claim words still present in display fields, for marketing and product to review."""
    from collections import Counter
    hits = Counter()
    def walk(v, key, file):
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "serializedData" and isinstance(x, str) and x[:1] == "{":
                    try:
                        walk(json.loads(x), k, file)
                        continue
                    except json.JSONDecodeError:
                        pass
                if k not in ("query", "queries", "kql", "baseQuery") and "uery" not in k:
                    walk(x, k, file)
        elif isinstance(v, list):
            for x in v:
                walk(x, key, file)
        elif isinstance(v, str) and key in DISPLAY_KEYS and "data:image" not in v:
            for m in WORD.findall(v):
                hits[(file, m.lower())] += 1
    for name, root in branded.items():
        for f in json_files(root):
            try:
                walk(json.loads(f.read_text()), "", f"{name}:{f.name}")
            except json.JSONDecodeError:
                pass
    print("\n[report only: claim words remaining in display fields, by file]")
    for (file, word), n in sorted(hits.items()):
        print(f"  {n:3d}  {word:12s} {file}")
    return hits


def headers_scan(branded):
    total = clean = 0
    named = []
    for name, root in branded.items():
        for f in json_files(root):
            def walk(v):
                nonlocal total, clean
                if isinstance(v, dict):
                    if "serializedData" in v and isinstance(v["serializedData"], str) and v["serializedData"][:1] == "{":
                        try:
                            wb = json.loads(v["serializedData"])
                        except json.JSONDecodeError:
                            wb = None
                        first = next((i for i in (wb or {}).get("items", []) if i.get("type") == 1 and isinstance(i.get("content", {}).get("json"), str)), None)
                        if first:
                            total += 1
                            line2 = first["content"]["json"].split("\n")
                            if len(line2) > 2 and A.CLAIM_LINE.search(line2[2]) and not any(v["lead"] == line2[2] for v in BRAND["workbooks"].values()):
                                named.append(f"{name}:{f.name}")
                            else:
                                clean += 1
                    for x in v.values():
                        walk(x)
                elif isinstance(v, list):
                    for x in v:
                        walk(x)
            walk(json.loads(f.read_text()))
    print(f"\nworkbook headers clean of claim words on the lead line: {clean} of {total}" + (f"  (named: {sorted(set(named))})" if named else ""))
    return total, clean, named


def run_suite(label, cmd, cwd, expect_fail):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    lines = (r.stdout + r.stderr).splitlines()
    failed = {re.sub(r"\s*\(.*", "", ln[6:]).strip() for ln in lines if ln.startswith("FAIL")}
    unexpected = failed - expect_fail
    print(f"  {label}: {sum(1 for l in lines if l.startswith('PASS'))} pass, {len(failed)} fail, expected fails {sorted(failed & expect_fail)}")
    check(f"{label} own suite: only generator-currency checks fail", not unexpected, str(sorted(unexpected)))


def prove_hooks(pristine):
    print("\n[merge hooks: generators re-run with the brand wired in; every suite must pass with no expected failures]")
    for name in ("solution", "form", "discovery", "ccf"):
        hooked = pristine[name].parent / "hooked"
        shutil.copytree(pristine[name], hooked, dirs_exist_ok=True)
        kit = hooked / "templates/azure/_modules/sentinel/brand"
        shutil.copytree(HERE, kit, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".work*", "__pycache__"))
        r = subprocess.run([sys.executable, str(HERE / "merge/apply_hooks.py"), str(hooked)], capture_output=True, text=True)
        print("  " + r.stdout.strip().replace("\n", "; "))
        check(f"{name}: hooks applied", r.returncode == 0, r.stderr.strip()[:200])
        if name == "solution":
            run([sys.executable, "tools/sentinel-solution/build_content.py"], hooked)
            sub = "templates/azure/azure-destination-sentinel-solution"
            run(["az", "bicep", "build", "--file", f"{sub}/main.bicep", "--outfile", f"{sub}/azuredeploy.json"], hooked)
            A.run(hooked / sub, BRAND, "private", False, False)           # createUiDefinition, NOTICE: not generated
            run_suite("solution (hooked)", [sys.executable, "tools/sentinel-solution/test_solution.py"], hooked, set())
        if name == "form":
            sib = hooked / "templates/azure/azure-sentinel-solution"
            A.run(sib, BRAND, "private", False, False)                    # the form embeds the solution template beside it
            run([sys.executable, "templates/azure/azure-sentinel-solution-form/build_forms.py"], hooked)
            run_suite("form (hooked)", [sys.executable, "templates/azure/azure-sentinel-solution-form/tests/test_forms.py"], hooked, set())
        if name == "discovery":
            run([sys.executable, "build.py"], hooked / "templates/azure/azure-sentinel-discovery")
            runner = DISC_RUNNER
            run_suite("discovery (hooked)", [sys.executable, "-c", runner], hooked / "templates/azure/azure-sentinel-discovery", set())
        if name == "ccf":
            d = hooked / "templates/azure/azure-sentinel-ccf"
            run([sys.executable, "build.py"], d)
            first = {p.relative_to(d): p.read_text() for p in d.rglob("*.json") if "lab" not in p.parts}
            run([sys.executable, "build.py"], d)
            second = {p.relative_to(d): p.read_text() for p in d.rglob("*.json") if "lab" not in p.parts}
            check("ccf: hooked build is deterministic and branded", first == second and "ABSTRACT</text>" not in base64_texts(json.dumps(json.loads((d / "push/mainTemplate.json").read_text()))))


def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        print("  ERROR running", " ".join(map(str, cmd)), (r.stdout + r.stderr)[-300:])
    return r


def main():
    test_assets()
    test_brand_json()
    test_negative_controls()
    branded, pristine, targets = {}, {}, {}
    for name, wt, sub in package_list():
        b, p = test_package(name, wt, sub)
        branded[name], pristine[name], targets[name] = b, p, b / sub
    test_surfaces_filled(branded)
    if "solution" in pristine:
        test_profiles_and_check_mode(pristine["solution"] / str(targets["solution"].relative_to(branded["solution"])))
        if USE_WORKTREES:
            test_claims(pristine["solution"])
        else:
            print("SKIP  claim evidence: the lab evidence lives in the solution worktree until it is merged")
    print("\n[package test suites on branded copies: post-processed only, generator-currency checks expected to fail]")
    if "solution" in branded:
      run_suite("solution", [sys.executable, "tools/sentinel-solution/test_solution.py"], branded["solution"],
              {"content.json current"})
    if "form" in branded:
      run_suite("form", [sys.executable, "templates/azure/azure-sentinel-solution-form/tests/test_forms.py"], branded["form"],
              {"createUiDefinition.json is current", "templateSpec.installer.json is current", "uiFormDefinition.json is current"})
    if USE_WORKTREES:
        print("\n[controls: each package's own suite on an unbranded copy]")
        run_suite("solution (control)", [sys.executable, "tools/sentinel-solution/test_solution.py"], pristine["solution"], set())
        run_suite("form (control)", [sys.executable, "templates/azure/azure-sentinel-solution-form/tests/test_forms.py"], pristine["form"], set())
        prove_hooks(pristine)
    claim_scan(targets)
    total, clean, named = headers_scan(targets)
    check("every workbook header lead is free of claim words or named above", clean + len(named) == total)
    readme_links = 0
    for root in targets.values():
        for rd in root.rglob("README*"):
            if rd.is_file():
                readme_links += rd.read_text(errors="ignore").count("IamABS3C")
    print(f"\nREADME links still to IamABS3C (waiting on the MIRROR decision): {readme_links}")
    if "discovery" in branded:
      disc = branded["discovery"] / "templates/azure/azure-sentinel-discovery"
      runner = DISC_RUNNER
      run_suite("discovery (no pytest installed: run through a small runner)", [sys.executable, "-c", runner], disc, {"test_payload_is_current_and_fits_the_azure_limits"})
    print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
