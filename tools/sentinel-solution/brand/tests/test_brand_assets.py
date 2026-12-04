"""The brand assets against the official mark, the diff gate's negative controls, claim evidence and a claim-word report.

Brought over from branch archive/sentinel-brand (tests/test_brand.py) and adapted to main's paths. The official mark is
vendored as assets/official-mark.svg (byte copy of the official abstract-logo-mark.svg), so CI needs nothing outside the
repo. scripts/generate_assets.py regenerates mark.svg and the PNGs from it.
"""
import json
import re
import shutil
import struct
import subprocess
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[4]
ASSETS = HERE / "assets"
OFFICIAL = ASSETS / "official-mark.svg"
BRAND = json.loads((HERE / "brand.json").read_text())


def svg_violations(svg_bytes):
    """Microsoft's Logos checklist, as written on the Learn page."""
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


def _paths(svg):
    return re.findall(r' d="([^"]+)"', svg)


def _tok(s):
    return re.findall(r"[A-Za-z]|-?\d+\.?\d*", s)


def test_mark_passes_the_logos_checklist():
    svg = (ASSETS / "mark.svg").read_bytes()
    assert not svg_violations(svg), svg_violations(svg)


def test_mark_is_the_official_mark_rounded():
    off, svg = OFFICIAL.read_text(), (ASSETS / "mark.svg").read_text()
    a_d, b_d = _paths(off), _paths(svg)
    assert len(a_d) == len(b_d) == 4
    assert all([t for t in _tok(x) if t.isalpha()] == [t for t in _tok(y) if t.isalpha()] for x, y in zip(a_d, b_d))
    coords = [abs(float(p) - float(q)) for x, y in zip(a_d, b_d) for p, q in zip(_tok(x), _tok(y)) if not p.isalpha()]
    assert max(coords) <= 0.006, f"max delta {max(coords):.4f}"
    fills = lambda s: re.findall(r'fill="([^"]+)"|stop-color="([^"]+)"', s)  # noqa: E731
    assert [f for f in fills(off) if "grad" not in str(f)] == [f for f in fills(svg) if "url" not in str(f)]


def test_mark_renders_like_the_official_mark():
    """512 px against white, more than 99.9% of pixels within 16/255. Needs rsvg-convert and Pillow, which CI lacks."""
    pil = pytest.importorskip("PIL.Image", reason="Pillow is not in requirements.txt; the pixel diff runs where it is installed")
    from PIL import ImageChops
    if not shutil.which("rsvg-convert"):
        pytest.skip("rsvg-convert not installed")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        for src, out in ((OFFICIAL, "o.png"), (ASSETS / "mark.svg", "m.png")):
            subprocess.run(["rsvg-convert", "-w", "512", "-o", f"{tmp}/{out}", str(src)], check=True)
        flat = lambda f: pil.alpha_composite(pil.new("RGBA", pil.open(f).size, "white"), pil.open(f).convert("RGBA")).convert("RGB")  # noqa: E731
        d = ImageChops.difference(flat(f"{tmp}/o.png"), flat(f"{tmp}/m.png"))
        px = list(d.getdata())
        bad = sum(1 for p in px if max(p) > 16)
        assert bad / len(px) < 0.001, f"{bad}/{len(px)} differ more"


@pytest.mark.parametrize("name,w,h", [("partner-large-300.png", 300, 300), ("partner-medium-90.png", 90, 90),
                                      ("partner-small-48.png", 48, 48), ("entra-app-215.png", 215, 215),
                                      ("integration-icon-300.png", 300, 300)])
def test_png_sizes(name, w, h):
    b = (ASSETS / name).read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", b[16:24]) == (w, h) and len(b) <= 100_000


def test_png_backgrounds():
    """Entra needs a solid background; Partner Center allows a transparent one."""
    pil = pytest.importorskip("PIL.Image", reason="Pillow is not in requirements.txt")
    alpha_min = lambda f: pil.open(f).convert("RGBA").getextrema()[3][0]  # noqa: E731
    assert alpha_min(ASSETS / "entra-app-215.png") == 255
    assert alpha_min(ASSETS / "partner-large-300.png") == 0


def test_the_entra_logo_the_template_uploads_is_the_brand_asset():
    assert (REPO / "templates/azure/_modules/sentinel-app-logo.png").read_bytes() == (ASSETS / "entra-app-215.png").read_bytes()


def test_lockups_are_byte_copies_published_in_the_template_folder():
    sol = REPO / "templates/azure/azure-destination-sentinel-solution"
    for f in ("abstract-logo-black.svg", "abstract-logo-white.svg"):
        assert (ASSETS / f).read_bytes() == (sol / f).read_bytes(), f


def test_every_asset_brand_json_names_exists():
    missing = [v for v in BRAND["assets"].values() if not (HERE / v).is_file()]
    assert missing == []


# --- the diff gate: only display fields may change ------------------------------------------------------------------
ALLOW = re.compile(r"\.(description|displayName|title|descriptionMarkdown|descriptionHtml|logo|icon|publisher|publisherDisplayName"
                   r"|author|support|providers|json|metadata\b.*|tags)$")
FORBIDDEN_TYPES = re.compile(r"\.(parameters|outputs|variables)\.")


def _diff(a, b, path="$"):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in set(a) | set(b):
            out += _diff(a.get(k), b.get(k), f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [path]


def violations_of(a, b, rtype="a/b"):
    """Changed paths a brand pass may not touch: anything but a display field, and displayName/description only on the
    resource types whose display text is the brand's (contentTemplates, templateSpecs, contentPackages)."""
    bad = []
    for p in _diff(a, b):
        if not ALLOW.search(p) or FORBIDDEN_TYPES.search(p):
            bad.append(p)
        elif re.search(r"\.properties\.(description|displayName)$", p) and rtype.split("/")[-1] not in ("contentTemplates", "templateSpecs", "contentPackages"):
            bad.append(p)
    return bad


def test_negative_controls():
    a = {"$schema": "x/deploymentTemplate.json#", "parameters": {"p": {"defaultValue": 1}},
         "resources": [{"type": "a/b", "name": "n", "properties": {"description": "d"}}]}
    cases = {
        "parameter default change": lambda b: b["parameters"]["p"].__setitem__("defaultValue", 2),
        "resource rename": lambda b: b["resources"][0].__setitem__("name", "m"),
        "new query field": lambda b: b["resources"][0]["properties"].__setitem__("kql", "x"),
        "displayName on a non-templateSpec resource": lambda b: b["resources"][0]["properties"].__setitem__("displayName", "z"),
        "description on an unlisted resource type": lambda b: b["resources"][0]["properties"].__setitem__("description", "z"),
    }
    for label, change in cases.items():
        b = json.loads(json.dumps(a))
        change(b)
        assert violations_of(a, b), f"the gate let a {label} through"
    # and the positive control: a description on a content template is allowed
    b = json.loads(json.dumps(a))
    b["resources"][0]["properties"]["description"] = "z"
    assert violations_of(a, b, "Microsoft.OperationalInsights/workspaces/providers/contentTemplates") == []


def test_claims():
    """Every claim's evidence file exists (a public web page, cited by its https address, is checked by linkcheck instead)."""
    missing = [f"{c['id']}: {rel}" for c in BRAND["claims"] for rel in c["evidence"]
               if not rel.startswith("https://") and not (REPO / rel).exists()]
    assert missing == []


# --- report only: claim words left in display fields, for marketing and product to review -------------------------------
WORD = re.compile(r"(?i)\breduc\w*|\bcost\w*|\bROI\b|\bTCO\b|\d+\s?%")
DISPLAY_KEYS = {"description", "descriptionMarkdown", "displayName", "title", "json"}


def claim_scan(docs):
    hits = Counter()

    def walk(v, key, file):
        if isinstance(v, dict):
            for k, x in v.items():
                if isinstance(x, str) and x[:1] == "{" and k in ("serializedData", "hubWorkbook"):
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
    for f in docs:
        walk(json.loads(f.read_text()), "", f.name)
    return hits


def test_claim_scan_reports(capsys):
    sol = REPO / "templates/azure/azure-destination-sentinel-solution"
    hits = claim_scan([sol / "content/content.json", sol / "createUiDefinition.json"])
    with capsys.disabled():
        print("\nclaim words in display fields (report only):", dict(sorted(hits.items())) or "none")
    # The audit's item 14: the daily summary is named for volume and aggregation, not reduction.
    assert not any(w.startswith("reduc") for (f, w) in hits if f == "content.json"), hits
