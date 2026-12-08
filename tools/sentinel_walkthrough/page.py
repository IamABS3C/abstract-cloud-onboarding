"""The Sentinel setup playbook: docs/public/sentinel-walkthrough/index.html, rendered from walkthrough.json.

    python -m tools.sentinel_walkthrough.page            # index.html, shots/, files/assembled/, the zip of every file
    python -m tools.sentinel_walkthrough.pdf_edition     # the PDF edition, from the same content

One guided flow. At the top the reader picks a method from five cards (T.CARDS) and, under Options, the vendors, the
workspace and the three template switches. Below, one numbered list holds the steps of that method only, each with its
reason, its actions or command, its files, its Done when and a closed More detail that carries the detail the chapters
used to hold. Check it worked follows the last step, then one closed Reference. The page is static HTML with every
expander closed; page.js filters it by the reader's choices and renumbers the steps, and it reads correctly with no
choice made (the Deploy to Azure form, CEF sources). A command block or query is printed only when blocks.block_ok /
query_ok finds its proof; the build stops on a block it would have to print without one, and on any wording the house
rules ban.
"""
from __future__ import annotations

import argparse
import copy
import html
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

from tools.sentinel_guides import arm
from tools.templates import homes
from tools.sentinel_walkthrough.reworded import REWORDED
from tools.sentinel_playbook import settings_ref
from tools.sentinel_walkthrough import blocks, kql_ref, model as m, page_text as T, vendor_content as vc

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "docs/public/sentinel-walkthrough"
PUBLIC = REPO / "docs/public"
KIT = HERE / "kit"
LOGOS = REPO / "docs/public/brand"
sys.path.insert(0, str(REPO / "tools/sentinel-solution/form"))
import help_text  # noqa: E402  the Deploy to Azure form's help text, by control name
E = html.escape
# JetBrains Mono NL (no ligatures) is served beside the page: fonts/*.woff2, converted from the kit's OFL files.
MONO_FILES = {400: "JetBrainsMonoNL-Regular.woff2", 500: "JetBrainsMonoNL-Medium.woff2", 700: "JetBrainsMonoNL-Bold.woff2"}
# Barlow and Barlow Semi Condensed are served beside the page too (brand audit item 22), converted from the CS kit's OFL
# files, so a reader offline or behind a proxy that blocks Google Fonts still sees the brand fonts.
BARLOW_FILES = {("Barlow", 400): "Barlow-Regular.woff2", ("Barlow", 500): "Barlow-Medium.woff2", ("Barlow", 600): "Barlow-SemiBold.woff2",
                ("Barlow", 700): "Barlow-Bold.woff2", ("Barlow Semi Condensed", 600): "BarlowSemiCondensed-SemiBold.woff2",
                ("Barlow Semi Condensed", 700): "BarlowSemiCondensed-Bold.woff2", ("Barlow Semi Condensed", 800): "BarlowSemiCondensed-ExtraBold.woff2"}
FONT_LICENCES = ["OFL-JetBrainsMono.txt", "OFL-Barlow.txt", "OFL-BarlowSemiCondensed.txt"]
# Everything the page links is beside it on the public site, or on one of these public hosts.
PUBLIC_SITE = homes.guide_site("sentinel-walkthrough")  # tools/templates/homes.json
ALLOWED_HOSTS = {"learn.microsoft.com", "portal.azure.com"}
FOLDER = "abstract-manual"   # the one folder the zip unpacks to; every command reads its files from it
EXPOSED = {"method", "sources", "options.workspace", "options.appMode", "options.installContentHub", "options.createDestination"}
METHOD_TAB = {"template-portal": "Form", "template-cli": "Azure CLI", "template-powershell": "Azure PowerShell", "bicep": "Bicep",
              "manual-portal": "Portal", "manual-cli": "Azure CLI", "manual-powershell": "Azure PowerShell", "menu-cli": "Bash",
              "menu-powershell": "PowerShell"}
FALLBACK = {"template-powershell": "template-cli", "manual-powershell": "manual-cli", "bicep": "template-cli", "menu-powershell": "menu-cli"}
# wording the house rules keep off a customer page (checked on the visible text, outside code blocks)
BANNED = re.compile(
    r"Run in the lab|\blabs?\b|\btested\b|\bverified\b|\bmeasured\b|\bwe ran\b|Not run\b|\bbeats\b|Cribl|DataBahn|Bindplane|"
    r"param_map|content_hub|store_raw_events|ingestion_modes|tools/|\barm\.py|manual\.py|\bevidence\b|\bmirror\b|PR #\d|"
    r"Netskope|abstract-dcr-main|\b12\.\d\b|\b(?:step|component)s? \d|\b5[ab]\b|command routes|\s>\s|step-by-step guide|template guide|not re-proven|Not labelled|awaiting|\btest (?:subscription|group|names?|workspace|tenant)\b|page_fills|the page (?:fills|builds|shows|puts|sets|lists)|assembled by|your answers|default answers|\bdefects?\b|\bbug\b|[§→↑›]", re.I)


def model() -> dict:
    return json.loads((OUT / "walkthrough.json").read_text())


# ---------------------------------------------------------------------------------------------------------------------
# Text hygiene
# ---------------------------------------------------------------------------------------------------------------------
# PowerShell is back on the page (2026-12-04): every PowerShell block shown has a passing run in proof.json (Azure Cloud
# Shell, capture-1203 ps-proof.json, or the local PowerShell 7 lab run). What has no run stays off: the guided installer
# script, NO_PS below, whose sentences, clicks and download are dropped. A block without proof is dropped by variant().
NO_PS = re.compile(r"Install-AbstractSentinel\.ps1")
PS_METHODS = {"template-powershell", "manual-powershell"}
PAGE_HIDDEN_STEPS: set[str] = set()
_SWAPS = [
    (r"appears a few minutes after Microsoft Sentinel is switched on\. On a brand-new workspace, if the deployment", "appears shortly after Microsoft Sentinel is switched on. If the deployment"),
    (r"This role lets the Abstract app send events through this rule and nothing else; it cannot read data or change the rule\.",
     "The app needs one role, Monitoring Metrics Publisher, on this rule. It lets the app send data (Metrics/Write and Telemetry/Write). It has no action to read log data or change the rule."),
    (r"wait five minutes and deploy again with the same values", "wait, then deploy again with the same values"),
    (r"It installs switched off and needs the rules from 12\.2\.", "It installs switched off and needs the analytics rules."),
    (r"\s*Install it first if you install any of 12\.2 to 12\.4\.", ""),
    (r" › then as in component 3\. The wizard's own dataflow does not carry the template's category selection: replace the rule from the what-if route in component 4\.",
     ", then the same pages as for AbstractEventLogs_CL. The wizard's own dataflow does not select event categories; the ARM template adds that route."),
    (r"Download azuredeploy\.json below and keep it next to your parameters file\.",
     "azuredeploy.json is in the abstract-manual folder you unpacked. Run the template commands from inside that folder."),
    (r", open in a second tab for step 2", ", open in a second tab for the app registration"),
    (r"Step 8 finds the app through it", "The role assignment on the rule finds the app through it"),
    (r"\s*\(step \d+\)", ""),
    (r"from the command routes, or the (<code>[^<]*</code>) name from 5a or 5b", r"when you deployed from a shell, or the \1 name the portal gave it"),
    (r"step 6 replaces it with the Check Point rule under the same name", "the rule you deploy next replaces it under the same name"),
    (r"The secret value you stored in step 2", "The secret value you stored when you registered the app"),
    (r"The step 6 deployment's Outputs show the same value", "The rule deployment's Outputs show the same value"),
    (r"step 8 gives it one role", "the role assignment gives it one role"),
    (r"step 8's role", "the role assignment"),
    (r"each query above", "each query below"),
    (r",? with Check Point beside it", ""),
    (r"\s*\((?:param_map form paths|content_hub|store_raw_events)\)", ""),
    (r"\(built by the page for your answers\)", "(from this step's downloads)"),
    (r"the page lists for your (answers|vendors)", r"listed below for your \1"),
    (r"the page builds it from your answers \(only values that differ from the template's defaults\)",
     "it holds the values that differ from the template's defaults"),
    (r"\(the address is under More detail\)", "below"),
    (r"the page shows for abstract-dcr", "of the rule file you deployed"), (r"for your answers\b", "for your choices"),
    (r"See detail\.", ""), (r"See ingestion_modes\.", ""), (r"; the page sets it from the rules you turn on", ""),
    (r"\s*\(the step-by-step guide's [^)]*\)", ""), (r"The template guide's worked example\.", "The worked example, Check Point."),
    (r"The step-by-step guide's Check Point rule", "The Check Point rule"),
]


def clean(text: str) -> str:
    """Plain text from the model, in page wording, no internal names. Click paths keep their separators for chips()."""
    s = str(text)
    for rx, to in _SWAPS:
        s = re.sub(rx, to, s)
    return s.strip()


def chips(marked: str) -> str:
    """Click paths drawn as the kit's .where chips, never typed with a separator character."""
    def one(mt):
        pad = mt.group(0)[:len(mt.group(0)) - len(mt.group(0).lstrip())]   # the space before the path stays
        trail = mt.group(0)[len(mt.group(0).rstrip()):]
        lead, segs = m.split_path(mt.group(0))
        lead = pad + lead
        head, segs, tail = m.trim_path(segs)
        if len(segs) < 2 and not head:
            return lead + segs[0] + tail + trail
        return lead + head + '<span class="where inl">' + '<span class="sep" aria-hidden="true"></span>'.join(f"<span>{x}</span>" for x in segs if x) + "</span>" + tail + trail
    return m.PATH_RX.sub(one, marked).replace(m._SEP, ", ")


def ch(text: str) -> str:
    """Trusted inline HTML from the model (b, code, i only), cleaned, with its click paths as chips."""
    return chips(m.mark_paths(clean(text)))


def et(text: str) -> str:
    return chips(E(m.mark_paths(clean(text))))


def plain(text: str) -> str:
    """Cleaned text for attributes and comparisons: a click path reads 'A, B, C'."""
    return m.mark_paths(clean(text)).replace(m._SEP, ", ")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(\"'<])", clean(text)) if s.strip()]


def cap(html_text: str) -> str:
    """One style for Done when: a capital first letter, unless the sentence opens with a name (a file, a code value)."""
    mt = re.match(r"[a-z]+(?=[ ,])", html_text)
    return html_text[:1].upper() + html_text[1:] if mt else html_text


def safe_text(text: str) -> str:
    """The sentences of a model text that the house rules allow; the rest stay in the model."""
    return " ".join(s for s in sentences(text) if not BANNED.search(plain(s)) and not NO_PS.search(s))


def safe_blocks(fragment: str) -> str:
    """Top-level blocks of a model HTML fragment (advanced detail), minus any block the house rules would refuse, and minus the
    line that announces a block when the block itself is left out."""
    out, lead = [], None   # lead: a paragraph that ends with a colon, held until the block after it is known
    for mt in re.finditer(r"<(p|ol|ul|pre|table)\b[^>]*>.*?</\1>", fragment, re.S):
        blk = mt.group(0)
        words = plain(re.sub(r"<[^>]+>", " ", blk)).strip()
        drop = mt.group(1) in ("pre", "table") or "<pre" in blk or BANNED.search(words) or NO_PS.search(clean(blk))
        if mt.group(1) == "p" and words.endswith(":"):
            lead = None if drop else ch(blk)
            continue
        if not drop:
            out.append((lead or "" if mt.group(1) in ("ol", "ul") else "") + ch(blk))
        lead = None
    return "".join(out)


# ---------------------------------------------------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------------------------------------------------
def page_default(mod: dict) -> dict:
    a = copy.deepcopy(mod["default_answers"])
    a["sources"] = ["csl-cef", m.CATCH_ALL]
    a["options"]["playbooks"] = True   # as the form and the template have them: installed, waiting for a key
    return a


def _opt_note(mod: dict, path: str, vals) -> str:
    qid = path.split(".")[-1]
    q = next((q for q in mod["questions"] if q["id"] == qid), None)
    if not q:
        return ""
    if vals is None or vals == [True]:
        return q["label"]
    labels = {c["value"]: c["label"] for c in q.get("choices", [])}
    return f"{q['label']}: " + " or ".join(str(labels.get(v, v)) for v in vals)


def cond_split(mod: dict, cond):
    """(the part of a condition the chooser decides, notes for the options it does not expose)."""
    if cond is True or cond is None:
        return True, []
    if cond is False:
        return False, []
    (k, v), = cond.items()
    if k in ("all", "any"):
        parts = [cond_split(mod, c) for c in v]
        notes = [n for _, ns in parts for n in ns]
        cores = [c for c, _ in parts]
        if k == "all":
            cores = [c for c in cores if c is not True]
            return (True if not cores else cores[0] if len(cores) == 1 else {"all": cores}), notes
        return (True if any(c is True for c in cores) else {"any": cores}), notes
    if k == "not":
        core, notes = cond_split(mod, v)
        return (True if notes else {"not": core}), notes
    path, vals = (v, None) if k == "nonempty" else (k, v)
    if path in EXPOSED:
        return cond, []
    return True, [n for n in [_opt_note(mod, path, vals)] if n]


class Ctx:
    def __init__(self, mod: dict, pdf: bool = False, answers: dict | None = None):
        self.mod, self.pdf = mod, pdf
        self.default = answers or page_default(mod)
        self.proof = blocks.load_proof()
        self.blocks = {(b["step"], b["method"]): b for b in blocks.code_blocks(mod)}
        self.steps = {s["id"]: s for s in mod["steps"]}
        self.removed: list[str] = []
        self.shots: dict[str, Path] = {}
        self.fields = 0

    def when(self, cond, full: bool = False) -> str:
        """data-when attribute (and hidden when the default answers do not match). full keeps the options the chooser
        does not expose in the condition, so the quick start shows only what the default options need."""
        core = cond if full else cond_split(self.mod, cond)[0]
        if core is None:
            core = True
        if core is True:
            return ""
        hid = "" if m.applies(core, self.default) else " hidden"
        return f" data-when='{E(json.dumps(core, separators=(',', ':')), quote=True)}'{hid}"

    def on(self, cond) -> bool:
        core, _ = cond_split(self.mod, cond)
        return core is True or m.applies(core, self.default)

    def notes(self, cond) -> list[str]:
        return cond_split(self.mod, cond)[1]


# ---------------------------------------------------------------------------------------------------------------------
# Small HTML pieces (the kit's classes)
# ---------------------------------------------------------------------------------------------------------------------
def table(head: list[str], rows: list[list[str]], cls: str = "stack") -> str:
    th = "".join(f"<th>{E(h)}</th>" for h in head)
    tr = "".join("<tr" + (r[0] if isinstance(r, tuple) else "") + ">" + "".join(
        f'<td data-l="{E(h)}">{c}</td>' for h, c in zip(head, r[1] if isinstance(r, tuple) else r)) + "</tr>" for r in rows)
    return f'<div class="tbl"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def code(text: str, label: str = "") -> str:
    lab = f'<span class="lang">{E(label)}</span>' if label else ""
    return f'<div class="codewrap">{lab}<button class="copy" type="button">Copy</button><pre><code>{E(text)}</code></pre></div>'


def done(inner: str) -> str:
    return f'<p class="qdone"><b>Done when</b> {inner}</p>'


def note(inner: str, kind: str = "info") -> str:
    return f'<div class="callout {kind}"><p>{inner}</p></div>'


def count(n: int, word: str) -> str:
    return f"{n} {word[:-1] if n == 1 and word.endswith('s') else word}"


def expander(title: str, body: str, meta: str = "", attrs: str = "", cls: str = "qgroup", eid: str = "") -> str:
    m_ = f'<span class="qcount">{meta}</span>' if meta else ""
    i = f' id="{E(eid)}"' if eid else ""
    return f'<details class="{cls}"{i}{attrs}><summary>{title}{m_}</summary><div class="qmb">{body}</div></details>'


def tags(notes: list[str]) -> str:
    names = list(dict.fromkeys(n.split(":")[0] for n in notes))
    return f'<span class="opt">If you chose {E(names[0])}</span>' if names else ""


# Pictures of the earlier single, tabbed workbook: the four workbooks replaced it, so they are no longer shown.
RETIRED_SHOTS = re.compile(r"^(workbook-abstract-[\w-]+|workbook-checkpoint|workbooks-azure-list)\.webp$")


def fig(ctx: Ctx, shot: dict) -> str:
    src = (SHOT_SRC / shot["path"].split("/", 1)[1]) if shot["path"].startswith(W) else PUBLIC / shot["path"]
    if not src.is_file() or src.name.startswith("form-") or RETIRED_SHOTS.match(src.name):   # the form's pictures sit with the form, tab by tab
        return ""
    name = src.name if src.name not in ctx.shots or ctx.shots[src.name] == src else f"{src.parent.parent.name}-{src.name}"
    ctx.shots[name] = src
    cap = plain(safe_text(re.sub(r"\(name blurred\)", "", shot.get("caption", "")))) or name
    cap = re.sub(r"\s+,", ",", cap)
    return (f'<figure class="shot"><button class="zoom" type="button" data-src="shots/{E(name)}" aria-label="{E(cap)}">'
            f'<img src="shots/{E(name)}" alt="{E(cap)}" loading="lazy"></button><figcaption>{E(cap)}</figcaption></figure>')


# ---------------------------------------------------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------------------------------------------------
def variant(ctx: Ctx, step: dict, meth: str, with_done: bool = True) -> str | None:
    """One method's way through a step: clicks or a proven command block, its note and its Done when. None when the
    method has no printable variant here (a command block without proof is left off the page)."""
    v = step["do"].get(meth) or step["do"].get("*")
    if not v:
        return None
    out = []
    if v.get("code"):
        b = ctx.blocks[(step["id"], meth)]
        if not blocks.block_ok(b, ctx.proof):
            if b["id"] not in ctx.removed:
                ctx.removed.append(b["id"])
            return None
        out.append(code(b["code"], "PowerShell" if v["kind"] == "powershell" else "Bash"))
    elif v.get("clicks"):
        clicks = [c for c in v["clicks"] if not DROP_CLICK.search(c) and not NO_PS.search(clean(c))]
        if meth in m.TEMPLATED and step["id"] == "abstract-settings":   # the by-hand guide names its own app; a template deployment has another
            clicks = [c.replace("<code>abstract-sentinel-destination</code>", TEMPLATE_APP) for c in clicks]
        out.append('<ol class="qacts">' + "".join(f"<li>{ch(c)}</li>" for c in clicks) + "</ol>")
    nt = v.get("note", "")
    if nt and "checkpoint.parameters.json" not in nt and not BANNED.search(nt) and not NO_PS.search(clean(nt)):
        out.append(f'<p class="qalt">{et(nt)}</p>')
    if v.get("also"):
        other = variant(ctx, step, v["also"], with_done=False)
        if other:
            out.append(other)
    if with_done and v.get("done_when"):
        out.append(done(cap(ch(v["done_when"]))))
    return "".join(out)


def downloads(ctx: Ctx, step: dict, methods: list[str] | None = None) -> str:
    rows = []
    for d in step.get("downloads", []):
        fid = d["file"]
        if fid == "createUiDefinition.json":   # the portal loads the form itself; the file is in the reference chapter
            continue
        meta = ctx.mod["files"][fid]
        cond = d.get("applies_when", True)
        if NO_PS.search(fid) or not on_some_card(ctx.mod, cond_split(ctx.mod, cond)[0]):   # a PowerShell-only file stays off the page
            continue
        if methods is not None and not any(m.applies(cond_split(ctx.mod, cond)[0], dict(ctx.default, method=x)) or not _method_cond(cond) for x in methods):
            continue
        w = ctx.when(cond)
        why = et(safe_text(d.get("note") or meta["what"]))
        if fid == "abstract.parameters.json":
            rows.append(f'<li{w}><button class="dlbtn" type="button" data-build="parameters">abstract.parameters.json</button> <span>{why} Built here from your choices.</span></li>')
        elif fid == "abstract-dcr.template.json":
            for c in main_sources(ctx.mod):
                rows.append(f"<li{ctx.when({'all': [cond, {'sources': [c['value']]}]})}><a class=\"dl\" href=\"files/assembled/{E(c['value'])}/abstract-dcr.template.json\" download>"
                            f"abstract-dcr.template.json</a> <span>The main rule for {E(c['label'])} and the catch-all.</span></li>")
            rows.append(f'<li{w}><a class="dl" href="files/rules/abstract-dcr.default.template.json" download>abstract-dcr.default.template.json</a> '
                        "<span>The main rule with no vendor table: every event goes to AbstractEventLogs_CL. For several vendors on one rule, use the ARM template: it assembles the rule for any combination.</span></li>")
        elif fid == m.FAMILY_FILE:
            for c in family_sources(ctx.mod):
                rows.append(f"<li{ctx.when({'all': [cond, {'sources': [c['value']]}]})}><a class=\"dl\" href=\"files/assembled/{E(c['value'])}/rules/family/abstract-dcr-{E(c['family'])}.template.json\" download>"
                            f"abstract-dcr-{E(c['family'])}.template.json</a> <span>The {E(c['family'])} family rule for {E(c['label'])}. Keep it alone in rules/family/.</span></li>")
        elif meta.get("assembled"):
            continue
        elif meta.get("page_fills"):
            vend = [c for c in ctx.mod["questions"][1]["choices"] if c["value"] != m.CATCH_ALL]
            for c in vend:
                rows.append(f"<li{ctx.when({'all': [cond, {'sources': [c['value']]}]})}><a class=\"dl\" href=\"files/assembled/{E(c['value'])}/{E(fid)}\" download>{E(fid)}</a> "
                            f"<span>{why} Filled for {E(c['label'])}.</span></li>")
            none = {"not": {"sources": [c["value"] for c in vend]}}
            rows.append(f"<li{ctx.when({'all': [cond, none]})}><a class=\"dl\" href=\"files/assembled/{NO_VENDOR}/{E(fid)}\" download>{E(fid)}</a> <span>{why} Filled for no vendor table.</span></li>")
        else:
            rows.append(f'<li{w}><a class="dl" href="files/{E(fid)}" download>{E(fid)}</a> <span>{why}</span></li>')
    return f'<ul class="dls">{"".join(rows)}</ul>' if rows else ""


def on_some_card(mod: dict, cond) -> bool:
    """True when some method card, with some vendors, can meet the condition."""
    every = [c["value"] for c in mod["questions"][1]["choices"]]
    base = page_default(mod)
    return any(m.applies(cond, dict(base, method=x, sources=srcs)) for x in CARD_METHODS for srcs in (base["sources"], every, [m.CATCH_ALL]))


def _method_cond(cond) -> bool:
    return "method" in json.dumps(cond)


def main_sources(mod: dict) -> list[dict]:
    return [c for c in mod["questions"][1]["choices"] if c["value"] != m.CATCH_ALL and not c["family_only"]]


def family_sources(mod: dict) -> list[dict]:
    return [c for c in mod["questions"][1]["choices"] if c.get("family_only")]


def template_does_html(ctx: Ctx, step: dict) -> str:
    td = step.get("template_does")
    if not td:
        return ""
    out = [f"<p>{et(td['what'])}</p>"]
    if td.get("needs"):
        out.append('<p><b>Before you turn it on</b></p><ul class="qlist">' + "".join(f"<li>{et(n)}</li>" for n in td["needs"]) + "</ul>")
    out.append("<p><b>What is left for you</b></p><ol class=\"qacts\">" + "".join(f"<li>{et(y)}</li>" for y in td["you_do"]) + "</ol>")
    prep = td.get("prepare")
    if prep:
        b = ctx.blocks[(step["id"], "template")]
        if blocks.block_ok(b, ctx.proof):
            out.append("<p>Create the identity and grant the permission once, from a shell where the settings of Before you start are set:</p>" + code(b["code"], "Bash"))
        elif b["id"] not in ctx.removed:
            ctx.removed.append(b["id"])
    rows = []
    for s in td["set"]:
        v = s["value"]
        val = "On" if v is True else "Off" if v is False else ("Leave empty" if v == "" else str(v))
        rows.append([" or ".join(et(f) for f in s["form"]) or "Not on the form: set the parameter", f"<code>{E(s['parameter'])}</code>",
                     f"<code>{E(val)}</code>" + (f"<br><span class=\"muted small\">{et(s['note'])}</span>" if s.get("note") else "")])
    out.append(table(["On the form", "Parameter", "Set to"], rows))
    out.append("<p>Read the result in the deployment's outputs: " + ", ".join(f"<code>{E(o)}</code>" for o in td["outputs"]) + ".</p>")
    out.append(done(cap(et(td["done_when"]))))
    return "".join(out)


def why_text(step: dict) -> str:
    return T.PARSER if step["id"] == "content-parser" else safe_text(step["why"])


def why_html(step: dict) -> str:
    """A step's reason. The model's text carries inline code and bold, so it is trusted HTML, cleaned."""
    return ch(why_text(step))


DROP_CLICK = re.compile(r"Validation sends one test record")
TEMPLATE_APP = "your Abstract app (Abstract-Sentinel-App when the template registered it)"


def step_methods(step: dict, group: list[str]) -> list[str]:
    if "*" in step["do"]:
        return ["*"]
    return [x for x in group if x in step["do"]]


def step_tabs(ctx: Ctx, step: dict, group: list[str]) -> str:
    """A step's variants as method tabs (chapters). A method whose block has no proof gets no tab."""
    ms = step_methods(step, group)
    if ms == ["*"]:
        return variant(ctx, step, "*") or ""
    panes, seen = [], {}
    for x in ms:
        h = variant(ctx, step, x)
        if h is None:
            continue
        if h in seen:   # same text for two methods (the Azure CLI block serves Bicep too): one pane, both labels
            panes[seen[h]][0].append(x)
            continue
        seen[h] = len(panes)
        panes.append(([x], h))
    if not panes:
        return ""
    if len(panes) == 1:
        return panes[0][1]
    bar = "".join(f'<button type="button" role="tab" data-i="{i}" data-m="{" ".join(xs)}" aria-selected="{str(i == 0).lower()}">'
                  f'{E(" and ".join(dict.fromkeys(METHOD_TAB[x] for x in xs)))}</button>' for i, (xs, _) in enumerate(panes))
    body = "".join(f'<div class="pane" data-i="{i}"{"" if i == 0 else " hidden"}>{h}</div>' for i, (_, h) in enumerate(panes))
    return f'<div class="mtabs"><div class="tabs" role="tablist">{bar}</div>{body}</div>'


def _title(step: dict) -> str:
    t = step["title"]
    return t[0].upper() + t[1:]


# ---------------------------------------------------------------------------------------------------------------------
# One guided flow: pick a method, then the numbered steps for that method only
# ---------------------------------------------------------------------------------------------------------------------
CARD_METHODS = [c[0] for c in T.CARDS]
CARD_HASH = {c[0]: c[1] for c in T.CARDS}
# a card that runs from a shell shows the PowerShell block beside the Azure CLI block wherever one has proof
GROUP = {"template-cli": ["template-cli", "template-powershell"], "menu-cli": ["menu-powershell", "menu-cli"]}
TEMPLATE_CARDS = [x for x in CARD_METHODS if x in m.TEMPLATED]
MANUAL_CARDS = [x for x in CARD_METHODS if x in m.MANUAL]


def step_core(mod: dict, step: dict):
    """The part of a step's condition the chooser decides (method, vendors, workspace, the three template switches)."""
    return cond_split(mod, step["applies_when"])[0]


def flow_ids(mod: dict, answers: dict) -> list[str]:
    """The numbered steps for these answers, in order. Verify follows them as Check it worked. page.js mirrors it."""
    return [s["id"] for s in mod["steps"] if s["id"] != "verify" and s["id"] not in PAGE_HIDDEN_STEPS and m.applies(step_core(mod, s), answers)]


def options_summary(mod: dict, answers: dict) -> str:
    """The Options line in words. page.js mirrors it."""
    labels = {c["value"]: c["label"] for c in mod["questions"][1]["choices"]}
    vend = [labels[s] for s in answers["sources"] if s != m.CATCH_ALL]
    o = answers["options"]
    out = ["Vendors: " + (", ".join(vend) or "none, everything goes to AbstractEventLogs_CL"),
           "Workspace: " + ("use an existing one" if o["workspace"] == "existing" else "create a new one")]
    if answers["method"] in m.TEMPLATED:
        extras = [name for k, on, name in T.EXTRAS if o.get(k) == on]
        out.append("The template also: " + (", ".join(extras) if extras else "nothing extra"))
    return " · ".join(out)


def way_blocks(ctx: Ctx, step: dict) -> list[tuple[object, str]]:
    """(condition, html) for the way through a step: one block per distinct text across the cards."""
    seen: dict[str, list[str]] = {}
    if "*" in step["do"]:
        own = [x for x in CARD_METHODS if x in step["do"]]
        if not own:
            return [(True, variant(ctx, step, "*") or "")]
        seen[variant(ctx, step, "*") or ""] = [x for x in CARD_METHODS if x not in own]
    for x in CARD_METHODS:
        if x not in step["do"] or (step["id"] == "abstract-settings" and x == "template-portal"):
            continue
        h = step_tabs(ctx, step, [g for g in GROUP.get(x, [x]) if g in step["do"]])
        if not h and FALLBACK.get(x) in step["do"]:
            h = step_tabs(ctx, step, [FALLBACK[x]])
            h = '<p class="qalt">This step uses the Azure CLI.</p>' + h if h else ""
        if h:
            seen.setdefault(h, []).append(x)
    return [({"method": xs}, h) for h, xs in seen.items()]


FILES_HEAD = {"shell": f"Each file is in the <code>{FOLDER}</code> folder you unpacked; the commands read it from there.",
              "portal": f"Each file is also in the <code>{FOLDER}</code> folder; the actions above say where to load it."}


def step_body(ctx: Ctx, step: dict) -> str:
    """The step itself: the actions or command for the chosen method, its files and its Done when."""
    td = step.get("template_does")
    inner = []
    if step["id"] == "before":   # what you need comes first; the files have one home: the zip, unpacked once
        title, _lede, body = all_parts_cache(ctx)["q-need"]
        inner.append(f'<div class="rpart need" id="q-need"><h4>{E(title)}</h4>{body}</div>')
        inner.append(f"<div{ctx.when({'method': ['template-cli', 'manual-portal']})}>{files_home()}</div>")
    if step["id"] == "abstract-settings":
        form = {"method": ["template-portal"]}
        dest = ctx.steps["abstract-destination"]["template_does"]["applies_when"]
        inner.append(f"<div{ctx.when({'all': [form, {'not': dest}]})}>{six_values(ctx)}</div>")
        inner.append(f"<div{ctx.when({'all': [form, dest]})}><p class=\"tdo\"><b>The template passes these values to Abstract.</b></p>"
                     "<p>With the destinations created by the template, there is nothing to collect: the deployment reads the six values itself.</p>"
                     + done("The output <code>abstractDestinations</code> lists the destination.") + "</div>")
    if step["id"] == "template-parameters":
        inner.append(params_help(ctx) + params_box(ctx))
    else:
        for cond, h in way_blocks(ctx, step):
            if td:
                cond = {"not": td["applies_when"]} if cond is True else {"all": [cond, {"not": td["applies_when"]}]}
            inner.append(f"<div{ctx.when(cond)}>{h}</div>")
    if td:
        inner.append(f"<div{ctx.when(td['applies_when'])}><p class=\"tdo\"><b>{et(td['title'])}.</b></p>{template_does_html(ctx, step)}</div>")
    if step["id"] == "template-deploy":
        inner.append(f"<div{ctx.when({'method': ['template-portal']})}><p><a class=\"btn\" href=\"{E(step['deploy_button'])}\" target=\"_blank\" rel=\"noopener\">Deploy to Azure</a></p>"
                     '<p><b>What to set for your choices</b></p><div class="formset">' + form_set_html(ctx, ctx.default) + "</div></div>")
    if step["id"] == "content-hub":
        inner.append(hub_list(ctx))
    if step.get("done_extra"):   # where the Object ID the template asks for comes from
        inner.append(f"<p class=\"qalt\"{ctx.when({'method': step['done_extra']['methods']})}>{et(step['done_extra']['text'])}</p>")
    inner.append(face(ctx, step))
    dl = downloads(ctx, step)
    if dl:
        shell = [x for x in CARD_METHODS if x not in ("template-portal", "manual-portal")]
        none = re.search(r"<li(?![^>]* hidden)[ >]", dl) is None   # page.js hides the head again whenever every file is hidden
        inner.append(f'<div class="files"{" hidden" if none else ""}><p class="fh"><b>Files for this step</b> '
                     f"<span{ctx.when({'method': shell})}>{FILES_HEAD['shell']}</span>"
                     f"<span{ctx.when({'not': {'method': shell}})}>{FILES_HEAD['portal']}</span></p>{dl}</div>")
    return "".join(inner)


def params_box(ctx: Ctx) -> str:
    return ('<div class="pbox"><p><b>Your parameters file</b></p><p class="muted">Built from your choices at the top of this page. Replace each value in angle brackets.</p>'
            f'<div class="paramsview">{code(json.dumps(m.params_file(ctx.default), indent=2), "JSON")}</div>'
            '<p><button class="btn" type="button" data-build="parameters">Download abstract.parameters.json</button></p></div>')


def rpart(pid: str, title: str, lede: str, body: str, attrs: str = "") -> str:
    """A block of former chapter detail, kept whole under its old anchor."""
    return (f'<div class="rpart" id="{E(pid)}"{attrs}><h4>{E(title)}</h4>' + (f'<p class="lead2">{lede}</p>' if lede else "") + body + "</div>")


def face(ctx: Ctx, step: dict) -> str:
    """The pictures a reader needs while doing the step, on the step itself (T.FACE). The rest stay under More detail."""
    out = []
    for name, cond in T.FACE.get(step["id"], []):
        shot = next((s for s in step.get("screenshots") or [] if s["path"].rsplit("/", 1)[-1] == name), None)
        h = fig(ctx, shot) if shot else form_fig(ctx, name)
        assert h, f"{step['id']}: no picture {name}"
        out.append(f"<div{ctx.when(cond)}>{h}</div>")
    return f'<div class="figs face">{"".join(out)}</div>' if out else ""


def step_more(ctx: Ctx, step: dict, parts: dict) -> str:
    """More detail: the whole reason, screenshots, the longer detail and the reference blocks that belong to this step."""
    out = [f'<p class="lead2">{why_html(step)}</p>'] if why_text(step) else []
    shown = {n for n, _c in T.FACE.get(step["id"], [])}
    figs = "".join(fig(ctx, s) for s in step.get("screenshots") or [] if s["path"].rsplit("/", 1)[-1] not in shown)
    if figs:
        out.append(expander("More pictures" if shown else "Screenshots", f'<div class="figs">{figs}</div>', cls="qmore2"))
    adv = safe_blocks(step.get("advanced") or "")
    if adv:
        out.append(adv)
    if step["id"] == "abstract-settings":   # the step itself shows the form reader the six values; here, each one in the portal
        out.append(f"<div{ctx.when({'method': ['template-portal']})}><p><b>Each value in the portal</b></p>{variant(ctx, step, 'template-portal') or ''}</div>")
    if step["id"] == "content-hub":   # what lights up for each vendor you chose
        for h in ctx.mod["content_hub"]:
            if h and h.get("solutions"):
                out.append(f"<div{ctx.when({'sources': [h['option']]})}><p><b>What lights up: {E(h['label'])}</b></p>{lights_html(ctx, h)}</div>")
    for pid, cond in STEP_PARTS.get(step["id"], []):
        title, lede, body = parts[pid]
        out.append(rpart(pid, title, lede, body, ctx.when(cond)))
    return "".join(out)


def title_for(step: dict, meth: str) -> str:
    """The step's title for one method, in the reader's words: the heading, the rail and the Next link all use it."""
    return _words(quick_terms(plain(T.TITLES.get(step["id"], {}).get(meth) or _title(step))))


def step_title(ctx: Ctx, step: dict) -> str:
    own = T.TITLES.get(step["id"])
    if own:
        rest = {"not": {"method": list(own)}}
        return f"<span{ctx.when(rest)}>{et(_title(step))}</span>" + "".join(f"<span{ctx.when({'method': [k]})}>{E(v)}</span>" for k, v in own.items())
    return et(_title(step))


def next_of(ctx: Ctx, sid: str) -> tuple[str, str]:
    """The step after this one, for the default answers (page.js recomputes it for the reader's choices)."""
    for meth in [ctx.default["method"]] + CARD_METHODS:
        ids = flow_ids(ctx.mod, dict(ctx.default, method=meth))
        if sid in ids:
            i = ids.index(sid)
            return ("s-" + ids[i + 1], title_for(ctx.steps[ids[i + 1]], meth)) if i + 1 < len(ids) else ("check", "Check it worked")
    return ("check", "Check it worked")


def flow_step(ctx: Ctx, step: dict, n: str, parts: dict) -> str:
    sid = step["id"]
    core = step_core(ctx.mod, step)
    why1 = (sentences(why_text(step)) or [""])[0]
    nid, ntitle = next_of(ctx, sid)
    head = (f'<div class="fhead"><span class="fnum" aria-hidden="true">{E(n)}</span><div class="ftit"><h3>{step_title(ctx, step)}{tags(ctx.notes(step["applies_when"]))}</h3>'
            + (f'<p class="fwhy">{ch(why1)}</p>' if why1 else "") + "</div>"
            f'<label class="fdone"><input type="checkbox" data-tick="{E(sid)}"><span>Done</span></label></div>')
    body = quick_terms(head + f'<div class="fbody">{step_body(ctx, step)}</div>')
    more = step_more(ctx, step, parts)
    more_html = f'<details class="more"><summary>More detail</summary><div class="qmb">{more}</div></details>' if more else ""
    nav = (f'<p class="fnav"><a class="nextlink" href="#{E(nid)}">Next: <span>{E(ntitle)}</span></a>'
           '<a class="totop" href="#top">Back to the top</a></p>')
    return f'<li class="fstep" id="s-{E(sid)}"{ctx.when(core, full=True)}>{body}{more_html}{nav}</li>'


def chooser(ctx: Ctx) -> str:
    mod, a = ctx.mod, ctx.default
    cards = []
    for meth, h, title, line in T.CARDS:
        chk = " checked" if meth == a["method"] else ""
        n = len(flow_ids(mod, dict(a, method=meth))) + 1   # Check it worked is the last step
        rec = '<em class="rec">Recommended</em>' if meth == "template-portal" else ""
        cards.append(f'<label class="card"><input type="radio" name="method" value="{meth}" data-hash="{h}"{chk}>'
                     f'<span class="ct">{E(title)}{rec}</span><span class="cl">{E(line)}</span>'
                     f'<span class="cc"><b data-count-for="{meth}">{n}</b> steps</span></label>')
    srcs = "".join(f'<label class="pick chip"><input type="checkbox" name="source" value="{E(c["value"])}"{" checked" if c["value"] in a["sources"] else ""}>'
                   f'<span>{E(c["label"])}</span></label>' for c in mod["questions"][1]["choices"] if c["value"] != m.CATCH_ALL)
    opts = "".join(f'<label class="pick"><input type="checkbox" name="opt" value="{k}"><span>{E(name)}</span></label>' for k, _on, name in T.EXTRAS)
    return ('<section class="chooser" id="chooser" aria-label="Your setup">'
            '<h3 class="chh">Choose how you <span class="bar">set it up</span></h3>'
            f'<div class="cards" role="radiogroup" aria-label="How you set it up">{"".join(cards)}</div>'
            f'<details class="opts" id="options"><summary><b>Options</b><span id="optsum">{E(options_summary(mod, a))}</span><span class="optedit">Change</span></summary>'
            '<div class="optbody"><p class="chlead">The steps and files below follow your choices. With nothing picked, '
            'the guide shows the Deploy to Azure form with CEF sources selected (for example Check Point, which arrives as CEF).</p>'
            f'<fieldset><legend>Vendors Abstract sends</legend><div class="pickrow chips">{srcs}</div>'
            '<p class="muted small">Everything else lands in AbstractEventLogs_CL, always.</p></fieldset>'
            '<fieldset><legend>Workspace</legend><div class="pickrow">'
            '<label class="pick"><input type="radio" name="workspace" value="new" checked><span>Create a new one</span></label>'
            '<label class="pick"><input type="radio" name="workspace" value="existing"><span>Use an existing one</span></label></div></fieldset>'
            f"<fieldset{ctx.when({'method': m.TEMPLATED})} id=\"optins\"><legend>Let the template also</legend><div class=\"pickrow\">{opts}</div></fieldset>"
            '<p class="chfoot"><span id="chsaved">Your choices are kept in this browser.</span> <button type="button" class="linkbtn" id="chreset">Reset</button></p>'
            "</div></details></section>")


def rail(ctx: Ctx, ids: list[str]) -> str:
    items = []
    for s in ctx.mod["steps"]:
        if s["id"] == "verify" or s["id"] in PAGE_HIDDEN_STEPS:
            continue
        n = str(ids.index(s["id"]) + 1) if s["id"] in ids else ""
        items.append(f'<li data-step="{E(s["id"])}"{ctx.when(step_core(ctx.mod, s), full=True)}><input type="checkbox" data-tick="{E(s["id"])}" aria-label="{E(plain(_title(s)))} done">'
                     f'<a href="#s-{E(s["id"])}"><b>{n}</b><span>{quick_terms(step_title(ctx, s))}</span></a></li>')
    items.append(f'<li class="rx rcheck"><a href="#check"><b id="railcheck">{len(ids) + 1}</b><span>Check it worked</span></a></li>')
    items.append('<li class="rx"><a href="#reference"><b></b><span>Reference</span></a></li>')
    return f'<nav class="rail" aria-label="Your steps"><p class="railh">Your steps</p><ol>{"".join(items)}</ol></nav>'


def check_section(ctx: Ctx) -> str:
    v = ctx.steps["verify"]
    figs = "".join(fig(ctx, s) for s in v.get("screenshots") or [])
    adv = safe_blocks(v.get("advanced") or "")
    more = (expander("Screenshots", f'<div class="figs">{figs}</div>', cls="qmore2") if figs else "") + adv
    body = ((f'<p class="lead2">{why_html(v)}</p>' if why_text(v) else "") + (variant(ctx, v, "*") or "")
            + rpart("verify-queries", "The queries", "One for each table group. The query on DCRLogErrors lists rows Azure refused, and should return none.", queries_html(ctx))
            + (f'<details class="more"><summary>More detail</summary><div class="qmb">{more}</div></details>' if more else ""))
    keep = ('<p class="lead">Run these queries again after a change. Between changes, the health rules watch the feed.</p>'
            + '<ul class="qlist">' + "".join(f"<li>{E(x)}</li>" for x in T.KEEP_CURRENT) + "</ul>")
    n = len(flow_ids(ctx.mod, ctx.default)) + 1
    return ('<section class="check" id="check"><p class="kicker">The last step</p>'
            f'<div class="chead"><span class="fnum" id="checknum" aria-hidden="true">{n}</span><h2 class="sh">Check it <span class="bar">worked</span></h2></div>'
            f'<div id="s-verify">{body}</div>'
            f'<h4>Keep it current</h4>{keep}<h4>Done when</h4><ul class="donelist">' + "".join(f"<li>{E(x)}</li>" for x in T.DONE_WHEN) + "</ul></section>")


def reference(ctx: Ctx, parts: dict) -> str:
    groups = []
    for gid, title, line, pids in REF_GROUPS + WEB_REF_GROUPS:
        body = "".join(rpart(pid.replace("@", "-"), *parts[pid.split("@")[0]]) for pid in pids)   # x@all: a second copy of a step's block
        groups.append(expander(f"<span>{E(title)}</span>", f'<p class="muted">{E(line)}</p>' + body, eid=gid))
    return ('<section class="refsec" id="reference"><details class="refall"><summary><span class="sh">Reference</span>'
            '<span class="refline">Every file, every setting, every vendor and table, scenarios, how many Abstract destinations, Microsoft\'s own way and the limits. Closed until you need it.</span></summary>'
            '<div class="refbody"><p class="muted">Inventory an existing workspace: see the <a href="../sentinel-discovery/">Sentinel Discovery package</a>.</p>'
            f'{"".join(groups)}</div></details></section>')


def render_flow(ctx: Ctx) -> tuple[str, list[str]]:
    """The numbered list, the rail beside it, Check it worked and the Reference."""
    parts = all_parts_cache(ctx)
    ids = flow_ids(ctx.mod, ctx.default)
    lis = "".join(flow_step(ctx, s, str(ids.index(s["id"]) + 1) if s["id"] in ids else "", parts) for s in ctx.mod["steps"] if s["id"] != "verify" and s["id"] not in PAGE_HIDDEN_STEPS)
    foot = (f'<p class="flowfoot">{E(T.SCENARIO_LINE)} <a href="#arm-scenarios">Scenarios, in the Reference</a></p>'
            f'<p class="flowfoot"><b>How many destinations.</b> {E(T.DEST_RULE)} <a href="#connect-count">How many destinations, in the Reference</a></p>')
    return (f'<div class="wrap flowgrid" id="steps">{rail(ctx, ids)}<div class="fmain"><ol class="flow">{lis}</ol>{foot}'
            f"{check_section(ctx)}{reference(ctx, parts)}</div></div>"), ids
def files_home() -> str:
    return ('<ol class="qacts"><li>Download <a class="dl" href="files/abstract-sentinel-files.zip" download>abstract-sentinel-files.zip</a> and unzip it. '
            f"It unpacks to one folder, <code>{FOLDER}</code>, which holds every file this guide uses.</li>"
            f"<li>Keep it where you can find it: the steps name the files in <code>./{FOLDER}</code>, and the commands read them from there.</li></ol>")


def six_values(ctx: Ctx) -> str:
    """Form mode: the six values of the Abstract destination, each with one place to read it."""
    script = {"options.appMode": ["CreateWithScript"]}
    rows = [
        (ctx.when({"not": script}), ["<b>Client ID</b>", et("Microsoft Entra admin center › App registrations › your app › Overview › Application (client) ID")]),
        (ctx.when(script), ["<b>Client ID</b>", "The deployment's Outputs page: <code>abstractAppClientId</code>"]),
        (ctx.when({"not": script}), ["<b>Client Secret Value</b>", "The value you stored when you created the app's secret"]),
        (ctx.when(script), ["<b>Client Secret Value</b>", "The Key Vault secret named by the output <code>abstractClientSecretUri</code>"]),
        ["<b>Application Tenant ID</b>", "The deployment's Outputs page: <code>abstractDestination</code>, the value <code>tenant_id</code>"],
        ["<b>Data Collection Rule ID</b>", "The deployment's Outputs page: <code>dataCollectionRuleImmutableId</code>"],
        ["<b>Data Collection Endpoint</b>", "The deployment's Outputs page: <code>dataCollectionEndpointUrl</code>"],
        ["<b>Log Stream Name</b>", "<code>Custom-AbstractEventLogs_CL</code>, also the output <code>logStreamName</code>"]]
    return ("<p>The Abstract destination asks for six values. Read each from one place:</p>" + table(["Value", "Where to read it"], rows)
            + done("You have all six values."))


def params_help(ctx: Ctx) -> str:
    """What the parameters file holds for the reader's choices, and each placeholder to replace."""
    script, dest = {"options.appMode": ["CreateWithScript"]}, {"options.createDestination": [True]}
    items = [
        ({"not": script}, f"<code>{E(arm.APP)}</code>: the service principal Object ID of the Abstract app. " + et("Microsoft Entra ID › Enterprise applications › the app › Overview › Object ID") + ". It is not the Object ID on the app registration."),
        ({"options.workspace": ["existing"]}, "<code>&lt;your-sentinel-workspace&gt;</code>: the name of your workspace. The file also sets <code>createWorkspace</code> to false. When the workspace is in another region than the resource group, add <code>existingWorkspaceLocation</code> with its region."),
        (script, f"<code>{E(m.APP_IDENTITY)}</code>: the Resource ID of the identity that registers the app."),
        (dest, f"<code>{E(m.VENDOR_ACCOUNT)}</code>: your Abstract vendor account ID."),
        ({"all": [dest, {"not": script}]}, f"<code>{E(m.APP_CLIENT)}</code>: the Application (client) ID of the Abstract app."),
    ]
    lis = "".join(f"<li{ctx.when(c)}>{h}</li>" for c, h in items)
    return ('<ol class="qacts"><li>Download <button class="dlbtn" type="button" data-build="parameters">abstract.parameters.json</button> below and save it in '
            f"<code>{FOLDER}</code>, beside <code>azuredeploy.json</code>. It holds the values that differ from the template's defaults.</li>"
            f"<li{ctx.when({'options.workspace': ['new']})}>With a new workspace the file names none: the template creates one and names it.</li>"
            f'<li>Replace each value in angle brackets:<ul class="qlist">{lis}</ul></li></ol>'
            + done("abstract.parameters.json holds your values in place of every placeholder."))


FALLBACK_ON = "When no other table takes the event (recommended)"


def form_rows(mod: dict, answers: dict) -> list[tuple[str, str]]:
    """(form field, value) for every mapped parameter these answers move off the template default. page.js mirrors it."""
    labels = {c["value"]: c["label"] for q in mod["questions"] for c in q.get("choices", [])}
    params = m.params_for(answers, mod["param_map"])
    rows = []
    for e in mod["param_map"]:
        v = params[e["parameter"]]
        if v == e["default"] or not e["form"]:
            continue
        if isinstance(v, bool):
            val = "On" if v else "Off"
        elif isinstance(v, list):
            val = ", ".join(str(labels.get(x, x)) for x in v) or "None"
        else:
            val = str(labels.get(v, v))
        field = e["form"][-1] if e["parameter"] in ("keyVaultMode",) else e["form"][0]
        if e["parameter"] == "excludeAsimFromAbstractTable":   # the form sets it from the Fallback table list
            field, val = "Data collection › Fallback table", FALLBACK_ON
        rows.append((field, val))
    return rows


def form_set_html(ctx: Ctx, answers: dict) -> str:
    rows = form_rows(ctx.mod, answers)
    return table(["Tab and field", "Set to"], [[et(a), E(b)] for a, b in base_rows(answers) + rows], cls="stack formset")


def base_rows(answers: dict) -> list[list[str]]:
    """The form fields every deployment sets, whatever the choices. page.js mirrors it."""
    ws = "Use existing, then pick your workspace" if answers["options"]["workspace"] == "existing" else "Create new"
    app = ("Create it with a deployment script" if answers["options"]["appMode"] == "CreateWithScript"
           else "Pick or register, then pick the app you registered by its name. Or choose Enter the Object ID and paste the service principal Object ID")
    return [["Basics › Resource group and Region", "Your resource group and its region"], ["Basics › Log Analytics workspace", ws],
            ["Abstract app › How to identify the Abstract app", app]]


HUB_RECORD = m.SOLUTION / "content/content-hub-solutions.json"   # what installContentHubSolutions installs, per vendor


def hub_by(ctx: Ctx, h: dict) -> str:
    """Who installs each of a vendor's solutions: the template for a solution with a recorded Content hub id (unless
    its install is on record as failed), you for the rest."""
    rec = json.loads(HUB_RECORD.read_text())["lanes"].get(h["option"], {})
    failed = set(ctx.proof.get("features", {}).get("content_hub_by_hand", []))
    ids = [i for i in rec.get("contentIds", []) if i not in failed]
    by_you = [x for x in h["solutions"] if x in rec.get("gap", "")] if ids else list(h["solutions"])
    by_template = [x for x in h["solutions"] if x not in by_you]
    out = []
    if by_template:
        out.append((", ".join(by_template) + ": " if by_you else "") + "the template, when you choose it")
    if by_you:
        out.append((", ".join(by_you) + ": " if by_template else "") + "you, from Content hub")
    text = "; ".join(out)
    return E(text[:1].upper() + text[1:])


def hub_list(ctx: Ctx) -> str:
    rows = []
    for h in ctx.mod["content_hub"]:
        if not h or not h.get("solutions"):
            continue
        rows.append((ctx.when({"sources": [h["option"]]}), [E(h["label"]), "<br>".join(E(s) for s in h["solutions"]), "<br>".join(f"<code>{E(t)}</code>" for t in h["tables"]), hub_by(ctx, h)]))
    return table(["Vendor", "Content hub solutions", "Table it reads", "Installed by"], rows, cls="stack wrapcode")


def queries_html(ctx: Ctx, quick: bool = False) -> str:
    out = []
    for q in blocks.queries(ctx.mod):
        src = next(x for x in ctx.steps["verify"]["queries"] if x["kql"] == q["kql"])
        if not blocks.query_ok(q, ctx.proof):
            ctx.removed.append(q["id"])
            continue
        kql = q["kql"]
        fill = ""
        if m.NATIVE_TOKEN in kql:
            fill = f'<p class="qalt">Replace <code>{m.NATIVE_TOKEN}</code> with the list of your vendor lanes, for example <code>["crowdstrike-fdr-process"]</code>.</p>'
        exp = "Returns no rows." if q["expect"] == "no rows" else "Returns a row count for each table that holds Abstract rows."
        nt = f'<p class="qalt">{et(safe_text(src["note"]))}</p>' if src.get("note") else ""
        head = ", ".join(q["tables"][:3]) + (" and the other ASIM tables" if len(q["tables"]) > 3 else "")
        out.append(f"<div class=\"qq\"{ctx.when(src.get('applies_when', True))}><p><b>{E(head)}</b> <span class=\"muted\">{exp}</span></p>{code(kql, 'KQL')}{fill}{nt}</div>")
    return "".join(out)


QUICK_TERMS = [   # the quick start says what a reader sees in Azure, not the template's internal words
    (r"[Ll]ane family rules?\b", lambda mt: "Family rule" + ("s" if mt.group(0).endswith("s") else "") if mt.group(0)[0] == "L" else "family rule" + ("s" if mt.group(0).endswith("s") else "")),
    (r"lane-family rule", "family rule"), (r"[Ll]ane families", "vendor families"), (r"[Ll]ane family", "vendor family"),
    (r"A vendor lane fills", "A vendor table route fills"), (r"vendor lanes", "vendor table routes"), (r"vendor lane", "vendor table route"),
    (r"the lanes on the main rule", "the vendor table routes on the main rule"), (r"your lanes write", "you chose"),
    (r"whose lane reads", "whose vendor table route reads"), (r"the rule its lane runs on", "the rule its vendor table is on"),
    (r"\b[Ee]ach lane\b", "each vendor table route"), (r"\bthe lane\b", "the vendor table route"), (r"\ba lane\b", "a vendor table route"),
    (r"\blanes\b", "vendor table routes"), (r"\blane\b", "vendor table route"),
    (r"and the catch-all", "and AbstractEventLogs_CL"), (r"the catch-all only", "AbstractEventLogs_CL only"), (r"[Tt]he catch-all", "AbstractEventLogs_CL"), (r"catch-all", "AbstractEventLogs_CL"),
    (r"creates the data plane \(", "creates the Azure side ("), (r"\bdata plane\b", "Azure side"),
]


def quick_terms(fragment: str) -> str:
    """Apply QUICK_TERMS to the text of the quick start, leaving tags, attributes and code alone."""
    out, depth = [], 0
    for part in re.split(r"(<[^>]+>)", fragment):
        if part.startswith("<"):
            if re.match(r"<(code|pre|script)\b|<a class=\"dl\"", part):
                depth += 1
            elif re.match(r"</(code|pre|script)>", part) or (part == "</a>" and depth):
                depth -= 1
        elif depth == 0 and part.strip():
            for rx, to in QUICK_TERMS:
                part = re.sub(rx, to, part)
        out.append(part)
    return "".join(out)

# ---------------------------------------------------------------------------------------------------------------------
# Chapter 1: the ARM template
# ---------------------------------------------------------------------------------------------------------------------
_FIELD_TYPES = {"TextBox", "DropDown", "CheckBox", "OptionsGroup", "Slider", "PasswordBox", "ServicePrincipalSelector", "ResourceSelector", "TagsByResource"}


def form_tabs(ui: dict) -> list[dict]:
    """The Deploy to Azure form, tab by tab: every field with its label, what it does, default and when to change it."""
    p = ui["parameters"]
    tabs = [("Basics", p["basics"])] + [(s["label"], s["elements"]) for s in p["steps"]]
    labels: dict[str, str] = {}

    def lab(e):
        l_ = e.get("label")
        if isinstance(l_, dict):
            return l_.get("sectionHeader") or l_.get("password") or next(iter(l_.values()))
        return l_ or {"TagsByResource": "Tags"}.get(e["type"].split(".")[-1], "")

    def index(els):
        for e in els:
            labels[e["name"]] = lab(e)
            index(e.get("elements", []))
    for _, els in tabs:
        index(els)
    out = []
    for tab, els in tabs:
        fields = []
        stops = []   # the form's blocking boxes: shown only on a dead end, they keep Create disabled

        def walk(items):
            for e in items:
                t = e["type"].split(".")[-1]
                if t == "Section":
                    walk(e.get("elements", []))
                    continue
                if e["name"].endswith("Block"):   # a ...Block box only carries a validation message: listed as a stop
                    if isinstance(e.get("toolTip"), str) and (lab(e), e["toolTip"]) not in stops:
                        stops.append((lab(e), e["toolTip"]))
                    continue
                if t not in _FIELD_TYPES:
                    continue
                tt = e.get("toolTip")
                if isinstance(tt, dict):
                    tt = tt.get("password") or next(iter(tt.values()), "")
                help_entry = help_text.HELP.get(e["name"])
                if help_entry:   # the form's help text in its parts (help_text.py): what it does and creates, the advice, the risk
                    parts = {"What": f"{help_entry['does']} {help_entry['creates']}", "When": help_entry["recommend"],
                             "Consequence": help_entry["watch"]}
                else:
                    bits = re.split(r"\s*\b(What|When|Consequence|Portal|Find yours|Find it):\s*", tt or "")
                    parts = {"What": bits[0].strip()} if bits[0].strip() else {}
                    for k, v in zip(bits[1::2], bits[2::2]):   # each piece is its own sentence: capital first letter, full stop between
                        v = v.strip()
                        prev = parts.get(k, "")
                        parts[k] = (prev + ("" if not prev or prev.endswith((".", "?", "!")) else ".") + " " + v[:1].upper() + v[1:]).strip() if prev else v
                dv = e.get("defaultValue")
                opts = {o["value"]: o["label"] for o in e.get("constraints", {}).get("allowedValues", []) if isinstance(o, dict) and "label" in o} \
                    if isinstance(e.get("constraints", {}).get("allowedValues"), list) else {}
                if t == "Slider":
                    default = f"{dv} {e.get('subLabel', '')}".strip()
                elif isinstance(dv, bool):
                    default = "On" if dv else "Off"
                elif isinstance(dv, str) and dv.startswith("["):
                    default = "Follows your other choices"
                elif isinstance(dv, list):
                    default = ", ".join(str(opts.get(x, x) if isinstance(x, (str, int, bool)) else opts.get(x.get("value"), x.get("label") or x.get("value") or "")) for x in dv) or "None selected"
                elif isinstance(dv, dict) or dv in (None, ""):
                    default = "Empty" if t in ("TextBox", "PasswordBox") else "None selected"
                else:
                    default = str(opts.get(dv, dv))
                vis = e.get("visible", True)
                shown = []
                if isinstance(vis, str):
                    if "basics('depth'), 'all'" in vis:
                        shown.append("Show every setting is chosen on Basics")
                    refs = [r for r in dict.fromkeys(re.findall(r"steps\('\w+'\)\.\w+\.(\w+)|basics\('(\w+)'\)", vis))]
                    names = [a or b for a, b in refs]
                    deps = [labels[n] for n in names if n not in ("depth", "choice", "partDataPlane", "partContent", e["name"]) and labels.get(n)]
                    if any(n in ("choice", "partDataPlane", "partContent") for n in names):
                        shown.append("its part is chosen on Basics")
                    if deps:
                        shown.append("you have set " + ", ".join(dict.fromkeys(deps)))
                cap = lambda x: x[:1].upper() + x[1:]  # noqa: E731
                own = T.FIELD_TEXT.get(e["name"], {})
                assert set(own) <= {"what", "when", "consequence"}
                words = lambda x: quick_terms(E(x, quote=False)).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")  # noqa: E731
                fields.append({"name": e["name"], "label": lab(e), "type": t, "what": own.get("what") or words(cap(parts.get("What", ""))), "default": default,
                               "when": own.get("when") or words(parts.get("When", "")), "consequence": own.get("consequence") or words(cap(parts.get("Consequence", ""))),
                               "weak": sorted(set(([] if parts.get("When") and parts.get("Consequence") and len(parts) > 1 else ["no What, When and Consequence"])
                                                  + [w.lower() for w in re.findall(r"\blanes?\b|catch-all|data plane", tt or "", re.I)])),
                               "find": parts.get("Portal") or parts.get("Find yours") or parts.get("Find it") or "",
                               "shown": "Shown when " + " and ".join(shown) + "." if shown else "",
                               "options": list(opts.values())})
        walk(els)
        out.append({"tab": tab, "fields": fields, "stops": stops})
    return out


# The form's tabs, captured from the portal with the published form, cropped to the form itself. Sources in shots/ beside this
# file; the build copies them. Key and secret boxes are empty in every picture.
W = "sentinel-walkthrough-src/"
FORM_SHOTS = {"Trust": [W + "form-trust-authors.webp"], "Basics": [W + "form-basics.webp"], "Abstract app": [W + "form-app.webp"],
              "Data collection": [W + "form-collection.webp", W + "block-dce-region.webp"], "ASIM": [W + "form-asim.webp"], "Data lake": [W + "form-lake.webp"],
              "Vendor tables": [W + "form-vendors-cef.webp", W + "block-family-only.webp"], "Content": [W + "form-content.webp"],
              "Playbooks": [W + "form-playbooks.webp"], "What gets installed": [W + "form-installed.webp"]}
FORM_CAPTIONS = {"form-trust-authors.webp": "The prompt the portal shows before the form. Select Yes, I trust the authors.",
                 "form-basics.webp": "Basics: the resource group and region, what to set up, how much to show, and the workspace.",
                 "form-app.webp": "Abstract app: choose Select existing, then Change selection, and pick your app. The warning goes away once an app is picked.",
                 "form-collection.webp": "Data collection: a new endpoint and a new rule, and the fallback table at its recommended choice.",
                 "block-dce-region.webp": "An existing endpoint in another region: Create stays disabled until you choose another endpoint or Create new.",
                 "form-asim.webp": "ASIM: leave the box clear unless your team uses Microsoft's ASIM content.",
                 "form-lake.webp": "Data lake, with the box ticked: the table's name and the event categories it takes. Leave it clear to keep the lake off.",
                 "form-vendors-cef.webp": "Vendor tables with CEF sources picked. The box at the bottom counts the dataflows the rule would have.",
                 "block-family-only.webp": "A vendor that needs its own family rule: tick the family the form names, and Create is enabled again.",
                 "form-content.webp": "Content: the analytics rules are installed, and Turn these rules on chooses the ones that run.",
                 "form-playbooks.webp": "Playbooks: the playbooks, where the Abstract API key is kept, and when ASTRO Verdict acts.",
                 "form-installed.webp": "What gets installed: every rule, hunting query, workbook, playbook and automation rule, by name."}
SHOT_SRC = HERE / "shots"   # captured for this guide


def form_fig(ctx: Ctx, name: str) -> str:
    """One picture of the form, by its file name."""
    src = SHOT_SRC / name
    if not src.is_file() or name not in FORM_CAPTIONS:
        return ""
    ctx.shots[name] = src
    cap = FORM_CAPTIONS[name]
    return (f'<figure class="shot"><button class="zoom" type="button" data-src="shots/{E(name)}" aria-label="{E(cap)}">'
            f'<img src="shots/{E(name)}" alt="{E(cap)}" loading="lazy"></button><figcaption>{E(cap)}</figcaption></figure>')


def form_shot(ctx: Ctx, tab: str) -> str:
    out = ""
    for rel in FORM_SHOTS.get(tab, []):
        name = rel.rsplit("/", 1)[-1]
        src = (SHOT_SRC / name) if "walkthrough-src" in rel else PUBLIC / rel
        if src.is_file():
            ctx.shots[name] = src
            cap = FORM_CAPTIONS[name]
            out += (f'<figure class="shot"><button class="zoom" type="button" data-src="shots/{E(name)}" aria-label="{E(cap)}">'
                    f'<img src="shots/{E(name)}" alt="{E(cap)}" loading="lazy"></button><figcaption>{E(cap)}</figcaption></figure>')
    return out


MODULES = {
    "Top level": "Resources in the main template itself.",
    "abstract-sentinel-app": "Registers the Abstract app, when the template is set to: the script, its Key Vault and the script identity's role on it.",
    "abstract-sentinel-data-plane": "The workspace side Abstract sends to: endpoint, rule, tables, error log and the role for the Abstract app.",
    "abstract-sentinel-dcr-<family>": "One Data Collection Rule for each family you move to its own rule.",
    "abstract-sentinel-content": "The Sentinel content package and every item in it, each behind its own switch.",
    "abstract-sentinel-playbook-grants": "The playbooks' roles on the API key secret and the workspace.",
    "abstract-sentinel-content-hub": "Installs the Microsoft solution of each selected vendor: an identity, its Microsoft Sentinel Contributor role on the resource group, and the install script.",
    "abstract-sentinel-destination": "Creates the Abstract destinations: an identity, its role on the two secrets, and the script.",
}


def nice_name(name: str, rtype: str) -> str:
    """A resource's name as a reader meets it: a literal name as it is, a computed one from the literals it is built of."""
    if "unused-key-vault" in name or "checkedApiKeyVaultName" in name:   # the API key vault; 'unused-key-vault' is only a placeholder
        return "abskvs-<hash>, or keyVaultName" + ("/" + name.rsplit("/", 1)[1] if "/" in name and not name.startswith("[") else "")
    if name == "from checkedVaultName":
        return "abskv-<hash>, or appKeyVaultName"
    name = name.replace("unused_CL", "<lakeTableName>")
    if not name.startswith("["):
        return name
    lits = [x for x in re.findall(r"'([^']*)'", name) if re.search(r"[A-Za-z]{3}", x) and "{" not in x and not re.match(r"Microsoft\.", x)]
    return " / ".join(dict.fromkeys(lits))[:80] or f"{rtype.rsplit('/', 1)[-1]}, named from your settings"


def module_name(res: dict) -> str:
    n = res["name"]
    return "abstract-sentinel-dcr-<family>" if "abstract-sentinel-dcr-" in n else n


def module_counts(tpl: dict) -> dict[str, int]:
    """Resources per module of the compiled template, nested deployments' resources included (the module itself is not counted)."""
    def inside(res):
        return sum(1 + (inside(r["properties"]["template"]["resources"]) if r["type"] == "Microsoft.Resources/deployments" else 0) for r in res)
    out = {"Top level": sum(1 for r in tpl["resources"] if r["type"] != "Microsoft.Resources/deployments")}
    for r in tpl["resources"]:
        if r["type"] == "Microsoft.Resources/deployments":
            out[module_name(r)] = inside(r["properties"]["template"]["resources"])
    return out


def resource_groups(tpl: dict) -> dict[str, list]:
    """The rows of 'what the template creates', one group per module, in the template's order. arm.walk gives each
    resource its evaluated name and purpose, in the same depth-first order as the template."""
    pools: dict[str, list] = {}   # module -> its walked rows; a resource takes the first unused row of its type
    cur = "Top level"
    for w in arm.walk(tpl):
        if w["depth"] == 0:
            cur = module_name({"name": w["name"]}) if w["type"] == "Microsoft.Resources/deployments" else "Top level"
            if w["type"] == "Microsoft.Resources/deployments":
                continue
        pools.setdefault(cur, []).append(w)
    module = ["Top level"]

    def row(res):
        pool = pools.get(module[0], [])
        w = next((x for x in pool if x["type"] == res["type"]), {})
        if w:
            pool.remove(w)
        name = nice_name(w.get("display") or w.get("name") or str(res["name"]), res["type"])
        text = MODULES.get(module_name(res), "") if res["type"] == "Microsoft.Resources/deployments" else safe_text(w.get("purpose", ""))
        text = text or T.RESOURCE_TEXT.get((module[0], res["type"].replace("Microsoft.", "")), "") or T.RESOURCE_TEXT[("", res["type"].replace("Microsoft.", ""))]
        only = ", ".join(f"<code>{E(p)}</code>" for p in w.get("params", [])) or "Always"
        return [f"<b>{et(name)}</b>" + (f' <span class="muted small">{E(w.get("kind"))}</span>' if w.get("kind") else ""),
                f"<code>{E(res['type'].replace('Microsoft.', ''))}</code>", et(text), only]

    def rows(res_list):
        out = []
        for r in res_list:
            out.append(row(r))
            if r["type"] == "Microsoft.Resources/deployments":
                out += rows(r["properties"]["template"]["resources"])
        return out
    groups: dict[str, list] = {"Top level": []}
    for r in tpl["resources"]:
        if r["type"] == "Microsoft.Resources/deployments":
            module[0] = module_name(r)
            if module[0] not in pools:   # a module the walk names by its expression
                module[0] = next((k for k in pools if k not in groups and k != "Top level"), module[0])
            groups[module_name(r)] = rows(r["properties"]["template"]["resources"])
        else:
            module[0] = "Top level"
            groups["Top level"].append(row(r))
    return groups
# ---------------------------------------------------------------------------------------------------------------------
# Detail that used to fill the chapters: each block is kept whole, under its old anchor, in a step's More detail or in
# the Reference
# ---------------------------------------------------------------------------------------------------------------------
Part = tuple[str, str, str]   # title, lede (HTML), body (HTML)


def arm_parts(ctx: Ctx) -> dict[str, Part]:
    S = ctx.steps
    P: dict[str, Part] = {}
    P["arm-before"] = ("Before you deploy", "The resource group and the template extras.",
                       '<ul class="qlist"><li>An existing workspace must be in the resource group you deploy to and already run Microsoft Sentinel.</li>'
                       "<li>Deploy in Incremental mode. Complete mode deletes everything else in the resource group.</li>"
                       "<li>The three template extras run as deployment scripts: the subscription needs the Microsoft.ContainerInstance and Microsoft.Storage providers registered, "
                       "and an Azure Policy that denies storage accounts with shared-key access or container instances blocks them.</li></ul>")
    P["hand-shell"] = ("Settings for the shell", "", "<p>Run the settings block of Before you start once in each shell session; later blocks read its values.</p>")
    P["arm-commands"] = ("The same deployment from a shell", "", '<p>The same template from a shell.</p>')
    # the form
    ui = json.loads((OUT / "files/createUiDefinition.json").read_text())
    fh = ['<p>The button opens the form in the Azure portal. Each tab below lists every field in the order the form shows it. '
          "Recommended settings shows the fields a new install needs; Show every setting, on Basics, shows the rest.</p>"
          "<p><b>Do you trust the authors code?</b> The portal asks this before it shows the form, because the form looks up your "
          "workspaces, endpoints, rules and vaults to fill its lists. Select <b>Yes, I trust the authors</b> to get the guided form. "
          "With No, the portal shows a plain list of the template's parameters instead. The lookups read and change nothing. Nothing is created "
          "until you select Create on the last tab.</p>"
          + form_shot(ctx, "Trust")]
    for t in form_tabs(ui):
        rows = []
        for f in t["fields"]:
            ctx.fields += 1
            opts = f'<br><span class="muted small">Choices: {E(", ".join(f["options"][:8]))}{" and more" if len(f["options"]) > 8 else ""}</span>' if f["options"] and f["type"] in ("OptionsGroup",) else ""
            when = f["when"][:1].upper() + f["when"][1:]
            rows.append([f"<b>{et(f['label'])}</b>" + (f'<br><span class="muted small">{et(f["shown"])}</span>' if f["shown"] else ""),
                         et(f["what"]) + opts + (f'<br><b>When to change it</b> {et(when)}' if when else "")
                         + (f'<br><span class="muted small">Where to look: {et(f["find"])}</span>' if f["find"] else ""),
                         f"<code>{et(f['default'])}</code>", et(f["consequence"])])
        stops = ("" if not t["stops"] else "<p><b>What keeps Create disabled on this tab.</b> Each of these choices would make Azure "
                 "refuse the deployment, or fail it part way, so the form shows a red box and a required field you cannot fill "
                 "until you change the choice:</p><ul>" + "".join(f"<li><b>{et(a)}</b>: {et(b)}</li>" for a, b in t["stops"]) + "</ul>")
        if not t["fields"]:
            fh.append(expander(f"<span>{E(t['tab'])}</span>", form_shot(ctx, t["tab"]) + f"<p>{E(T.LIST_TAB)}</p>", meta="Nothing to fill in",
                               eid=f"form-{re.sub(r'[^a-z]+', '-', t['tab'].lower())}"))
            continue
        fh.append(expander(f"<span>{E(t['tab'])}</span>", form_shot(ctx, t["tab"]) + table(["Field", "What it does", "Default", "Consequence"], rows, cls="stack fields") + stops,
                           meta=count(len(t['fields']), "fields"), eid=f"form-{re.sub(r'[^a-z]+', '-', t['tab'].lower())}"))
    fh.append(expander("<span>Review + create</span>", '<ol class="qacts"><li>Wait for validation to pass and read the summary.</li><li>Select <b>Create</b>.</li>'
                       "<li>Keep the deployment name shown at the top: the outputs are read from it.</li></ol>"
                       + "".join(fig(ctx, s) for s in S["template-outputs"].get("screenshots") or []), meta="Last tab"))
    P["arm-form"] = ("The Deploy to Azure form, tab by tab", "Every field: its label, what it does, its default and when to change it.", "".join(fh))
    opt = "".join(expander(f"<span>{et(S[sid]['template_does']['title'])}</span>", template_does_html(ctx, S[sid]), eid=f"optin-{sid}",
                           meta=E(S[sid]["template_does"]["main"]))
                  for sid in ("app", "content-hub", "abstract-destination"))
    P["arm-optins"] = ("Three things the template can do for you", "Register the app, install the Content hub solutions, create the Abstract destinations. Each is off until you choose it.",
                       note(E(T.OPTINS_NOTE), "info") + opt)
    tpl = json.loads((OUT / "files/azuredeploy.json").read_text())
    cr = "".join(expander(f"<span>{E(g)}</span>", (f"<p>{E(MODULES[g])}</p>" if MODULES.get(g) else "") + table(["Resource", "Type", "What it is for", "Depends on"], rows, cls="stack wrapcode"),
                          meta=count(len(rows), "resources")) for g, rows in resource_groups(tpl).items())
    P["arm-creates"] = ("What the template creates, resource by resource", "Each group is one part of the deployment; the last column names the settings that switch a resource on.", cr)
    use = dict(arm.OUTPUT_USE)
    use.update(T.OUTPUT_EXTRA)
    orow = [[f"<code>{E(o)}</code>", et(safe_text(use.get(o, "")))] for o in tpl["outputs"]]
    P["arm-outputs"] = ("Outputs", "What the deployment hands back, and where each value goes.", table(["Output", "What it is for"], orow))
    names = sorted(tpl["parameters"], key=len, reverse=True)
    pcode = lambda x: re.sub(r"(?<![\w<>-])(" + "|".join(names) + r"|abstract-dcr-&lt;family&gt;|abstract-dcr|abstract-dce|AbstractEventLogs_CL|deploy\.sh)(?![\w-])", r"<code>\1</code>", x)  # noqa: E731
    sc = "".join(expander(f"<span>{E(t)}</span>", f"<p><b>{et(short)}</b></p>" + '<ul class="qlist">' + "".join(f"<li>{pcode(et(x))}</li>" for x in pts) + "</ul>", eid=f"sc-{sid}")
                 for sid, t, short, pts in T.SCENARIOS)
    P["arm-scenarios"] = ("Scenarios: what happens to what you already have", "Open the case that matches yours.", sc)
    P["arm-first"] = ("On a new workspace", "The deployment waits for Microsoft Sentinel's own tables.", note(E(T.FIRST_DEPLOY), "info"))
    return P


# ---------------------------------------------------------------------------------------------------------------------
# Vendors, ingestion, files and settings
# ---------------------------------------------------------------------------------------------------------------------
def sources_parts(ctx: Ctx) -> dict[str, Part]:
    mod = ctx.mod
    hub = {h["option"]: h for h in mod["content_hub"] if h}
    rows = []
    for c in mod["questions"][1]["choices"]:
        h = hub.get(c["value"])
        sol = ", ".join(h["solutions"]) if h and h.get("solutions") else ("None needed" if c["value"] == m.CATCH_ALL else "Microsoft's built-in ASIM parsers")
        fam = c["family"] + (" (always its own rule)" if c["family_only"] else "")
        rows.append([f"<b>{E(c['label'])}</b><br><code>{E(c['value'])}</code>", "<br>".join(f"<code>{E(t)}</code>" for t in c["tables"]), E(fam), E(sol),
                     "On" if c["store_raw_events"] else "Not needed"])
    p1 = table(["Vendor option", "Table it fills", "Family rule", "Content hub solutions", "Store Raw Events"], rows, cls="stack wrapcode")
    det = []
    for c in mod["questions"][1]["choices"]:
        if c["value"] == m.CATCH_ALL:
            continue
        h = hub.get(c["value"]) or {}
        gives = "".join(f"<li>{et(g['source'])}: {et(g['gives'])}</li>" for g in h.get("gives") or [])
        body = (f"<p>{et(safe_text(c['detail']))}</p>" + (f"<p>{E(T.RAW_NOT_NEEDED[c['value']])}</p>" if c["value"] in m.RAW_NOT_NEEDED else "")
                + (f"<p><b>What the Microsoft solution gives you</b></p><ul class=\"qlist\">{gives}</ul>" if gives else "")
                + (f"<p>New table created when missing: {', '.join(f'<code>{E(t)}</code>' for t in c['new_tables'])}.</p>" if c["new_tables"] else "")
                + (f'<p><a href="#lights-{E(c["value"])}">What lights up for this vendor</a></p>' if hub.get(c["value"]) else ""))
        det.append(expander(f"<span>{E(c['label'])}</span>", body, meta=E(c["tables"][0]), eid=f"src-{c['value']}"))
    p3 = note(f"<b>The rule.</b> {E(T.ONE_PATH)}", "warn") + hub_list_static(ctx)
    return _parts([("sources-all", "Every vendor option", "Pick a vendor and Abstract fills the table Microsoft's content for it reads. Check Point is the worked example throughout: it arrives as CEF, in CommonSecurityLog.", p1),
            ("sources-detail", "Vendor by vendor", "What each option writes and what reads it.", "".join(det)),
            ("sources-hub", "Content hub solutions", "Install the solution; leave its connector disconnected.", p3)])


def _parts(rows: list[tuple[str, str, str, str]]) -> dict[str, Part]:
    return {pid: (title, lede, body) for pid, title, lede, body in rows}


def hub_list_static(ctx: Ctx) -> str:
    rows = [[E(h["label"]), "<br>".join(E(s) for s in h["solutions"]), "<br>".join(f"<code>{E(t)}</code>" for t in h["tables"]), hub_by(ctx, h)]
            for h in ctx.mod["content_hub"] if h and h.get("solutions")]
    return table(["Vendor", "Content hub solutions", "Table it reads", "Installed by"], rows, cls="stack wrapcode")


def _how(text: str) -> str:
    t = clean(text)
    t = re.sub(r"^step ([a-z-]+):?", lambda mt: "By hand, in the step for this component:", t)
    return safe_text(t)


def ingestion_parts(ctx: Ctx) -> dict[str, Part]:
    mod = ctx.mod
    q = {x["id"]: x for x in mod["questions"]}
    parts = []
    for key, qids in (("store-once", ["storeOnce", "excludeNativeVendorsFromAsim"]), ("asim", ["asim", "asimSchemas"])):
        title, intro = T.INGESTION_INTRO[key]
        rows = [[f"<b>{et(q[i]['label'])}</b>", et(safe_text(q[i]["detail"])), ", ".join(f"<code>{E(p)}</code>" for p in q[i]["parameters"]),
                 "<br>".join(et(f) for f in q[i]["form"])] for i in qids]
        parts.append((f"ing-{key}", title, E(intro), table(["Setting", "What it does", "Parameter", "On the form"], rows, cls="stack wrapcode")))
    rows = []
    for im in mod["ingestion_modes"]:
        how = im["how"]
        if im["parameter"] == "customTablePlan":   # one setting, four values: one row
            if im["value"] != "Keep":
                continue
            im = dict(im, what="The plan of AbstractEventLogs_CL: Keep, Analytics, Basic or Auxiliary")
        rows.append([f"<b>{et(im['what'])}</b>", et(safe_text(im["stated"])), f"<code>{E(im['parameter'])}</code>", et(_how(how.get("template-portal", "")).replace("Form: ", ""))])
    parts.append(("ing-plans", "Table plans, retention and the data lake",
                  "The plan of AbstractEventLogs_CL decides what can query it and what it costs; the lake table takes whole event categories at the data lake rate.",
                  table(["Choice", "What it means", "Parameter", "On the form"], rows, cls="stack wrapcode")))
    t, intro = T.INGESTION_INTRO["families"]
    fq = q["laneFamilies"]
    frows = [[f"<code>{E(c['value'])}</code>", et(c["what"]), f"<code>abstract-dcr-{E(c['value'])}</code>"] for c in fq["choices"]]
    lim = mod["assembly"]["limits"]
    parts.append(("ing-families", t, E(intro), table(["Family", "Its vendors", "Its own rule"], frows)
                  + f"<p>Limits Azure sets: {lim['dataflows_per_rule']} dataflows in a rule, and {lim['transform_chars']:,} characters in one transformation.</p>"
                  + f"<p>{et(safe_text(q['matchLaneKey']['detail']))}</p>"))
    t, intro = T.INGESTION_INTRO["destinations"]
    parts.append(("ing-destinations", t, E(intro), f"<p>{et(mod['abstract_side']['destinations'])}</p><p>{et(sentences(mod['abstract_side']['routing'])[0])}</p>"))
    return _parts(parts)


def content_parts(ctx: Ctx) -> dict[str, Part]:
    mod = ctx.mod
    q = {x["id"]: x for x in mod["questions"]}
    rows = [[f"<b>{et(c['label'])}</b>", et(safe_text(c.get("detail") or c["what"]))] for c in q["content"]["choices"]]
    p1 = table(["Item", "What it is"], rows) + "<p>With the template, each item is a switch on the Content tab and is on by default. The analytics rules install switched off: turn on the ones you want.</p>"
    conn = "".join(expander(f"<span>{et(sentences(c['what'])[0])}</span>", f"<p>{et(safe_text(c['what']))}</p><p>{et(safe_text(c.get('stated', '')))}</p>") for c in mod["connectors"])
    pb = (f"<p>{et(safe_text(q['playbooks']['detail']))}</p><p>{et(safe_text(q['keyVaultMode']['detail']))}</p>"
          + note("One Abstract API key serves the playbooks, the destinations the template creates, and later automation. It is stored once, in Key Vault, and its address is the output "
                 "<code>abstractApiKeySecretUri</code>.", "info"))
    return {"content-items": ("What is installed", "The package Abstract Security for Microsoft Sentinel, item by item.", p1),
            "content-connectors": ("The connector tile and Microsoft's connectors", "The tile shows status; it collects nothing.", conn),
            "content-playbooks": ("Playbooks and the shared API key", "Three playbooks, one key.", pb)}


def connect_parts(ctx: Ctx) -> dict[str, Part]:
    mod, S = ctx.mod, ctx.steps
    a = mod["abstract_side"]
    rows = [[f"<b>{et(f['label'])}</b>", et(f["step"]), et(f["where_in_azure"])] for f in a["fields"]]
    p1 = f"<p>In Abstract: {et(a['console_path'])}.</p>" + table(["Field in Abstract", "Section", "Where the value is in Azure"], rows)
    ways = (expander("<span>The template creates it</span>", template_does_html(ctx, S["abstract-destination"]), meta="Template")
            + expander("<span>A script creates it</span>", "<p>After a template deployment, <code>connect-abstract.sh</code> creates or updates the main rule's destination through the Abstract API from the deployment's outputs. "
                       "The output <code>abstractCommands</code> holds the command for your deployment.</p>" + downloads(ctx, S["abstract-destination"], None), meta="Script")
            + expander("<span>By hand in Abstract</span>", variant(ctx, S["abstract-destination"], "*") or "", meta="Abstract console"))
    raw = [c["label"] for c in mod["questions"][1]["choices"] if c.get("store_raw_events")]
    p3 = "<p><b>Sources that need Store Raw Events On</b></p><p>" + ", ".join(E(x) for x in raw) + ".</p>" + routes_html(ctx)
    fam: dict[str, list[str]] = {}
    main_v = []
    for c in mod["questions"][1]["choices"]:
        if c["value"] == m.CATCH_ALL:
            continue
        if c["family_only"]:
            fam.setdefault(c["family"], []).append(c["label"])
        else:
            main_v.append(c["label"] + (f" (unless you move the {c['family']} family to its own rule)" if c["family"] != "main" else ""))
            if c["family"] != "main":
                fam.setdefault(c["family"], []).append(c["label"] + " (when you move the family)")
    order = [e for e in mod["param_map"] if e["parameter"] == "laneFamilies"][0]["family_order"]
    drows = [["<code>&lt;base&gt;</code>", "<code>abstract-dcr</code>", E("; ".join(main_v)) + "; every source with no vendor table"]]
    drows += [[f"<code>&lt;base&gt;-{E(f)}</code>", f"<code>abstract-dcr-{E(f)}</code>", E("; ".join(fam[f]))] for f in order if f in fam]
    lim = mod["assembly"]["limits"]
    assert lim["dataflows_per_rule"] == 20 and lim["transform_chars"] == 15360
    count = (note(f"<b>The rule.</b> {E(T.DEST_RULE)}", "info") + f"<p>{E(T.DEST_ROUTE)}</p><p>{E(T.DEST_NAMES)}</p>"
             + table(["Destination name", "Its rule", "Vendors to route there"], drows, cls="stack dests")
             + f"<p><b>The six values of each destination</b></p><p>{E(T.DEST_VALUES)}</p>"
             + "<p><b>When to give a family its own rule</b></p><ul class=\"qlist\">" + "".join(f"<li>{E(x.format(family_only=', '.join(c['label'] for c in family_sources(mod))))}</li>" for x in T.DEST_WHEN) + "</ul>"
             + f'<p>Microsoft documents its limits in <a href="{E(T.MS_LIMITS[1])}" target="_blank" rel="noopener">{E(T.MS_LIMITS[0])}</a>.</p>')
    return {"connect-count": ("How many destinations, and how to name them", "One for each rule.", count),
            "connect-settings": ("The settings file", "Six values, with where each one is in the portal.", p1),
            "connect-destination": ("The destination, three ways", et(safe_text(S["abstract-destination"]["why"])), ways),
            "connect-routes": ("Routes", "Connect each source to the destination of the rule it belongs on.", p3)}


def routes_html(ctx: Ctx) -> str:
    """One expander per vendor: where to route it in Abstract, each route's filter on the rule, the table it feeds."""
    mod = ctx.mod
    lanes_by_opt: dict[str, list[dict]] = {}
    for c in mod["assembly"]["catalog"]:
        lanes_by_opt.setdefault(c["option"], []).append(c)
    routes = ['<p>One expander for each vendor you picked: where to route it in Abstract, the filter each route applies on the rule, and the table it feeds. '
              'A family rule is a second Data Collection Rule that holds one group of vendors, named <code>abstract-dcr-&lt;family&gt;</code>; it has its own destination in Abstract.</p>']
    for c in mod["questions"][1]["choices"]:
        if c["value"] == m.CATCH_ALL:
            body = ("<p>Route every source with no vendor table to the destination of the main rule, <code>abstract-dcr</code>. "
                    "No filter: the rule keeps each event no vendor table or ASIM table took.</p>")
            routes.append(expander(f"<span>{E(c['label'])}</span>", body, meta="Always on"))
            continue
        rule = f"abstract-dcr-{c['family']}" if c["family_only"] else "abstract-dcr" if c["family"] == "main" else "abstract-dcr, or abstract-dcr-" + c["family"] + " when you split that family off"
        always = " These routes always run on the main rule." if c["family"] == "main" else ""
        lrows = [[f"<code>{E(x['name'])}</code>", f"<code>{E(x['selectKql'])}</code>", f"<code>{E(x['outputStream'].replace('Custom-', '').replace('Microsoft-', ''))}</code>"] for x in lanes_by_opt.get(c["value"], [])]
        hub = next((h for h in mod["content_hub"] if h and h["option"] == c["value"]), None)
        sol = ", ".join(hub["solutions"]) if hub and hub.get("solutions") else "Microsoft's built-in ASIM parsers"
        body = (f"<p>Route this source in Abstract to the destination of <code>{E(rule)}</code>.{always}"
                + (" Set <b>Store Raw Events</b> to On for it: the rule rebuilds Microsoft's row from the original record." if c["store_raw_events"] else "") + "</p>"
                + table(["Route on the rule", "Filter", "Table it feeds"], lrows, cls="stack wrapcode")
                + f"<p>Read by: {E(sol)}.</p>")
        routes.append(expander(f"<span>{E(c['label'])}</span>", body, meta=E(", ".join(c["tables"][:2]) + (" and more" if len(c["tables"]) > 2 else "")),
                               attrs=ctx.when({"sources": [c["value"]]})))
    return "".join(routes)


def upkeep_parts(ctx: Ctx) -> dict[str, Part]:
    body = "".join(f"<h4>{E(t)}</h4>" + '<ul class="qlist">' + "".join(f"<li>{et(x)}</li>" for x in xs) + "</ul>" for t, xs in T.UPKEEP)
    body += '<div class="figs">' + _shot_fig(ctx, "installer-versions.webp", "Installer, V, Installed versus the latest: each item, the version installed, the latest, and the command that updates the ones behind.") + "</div>"
    return {"q-upkeep": ("What to do", "", body)}


def overview_parts(ctx: Ctx) -> dict[str, Part]:
    """What used to be the quick start's facts: how it fits together, what you need, what changes, the methods, Microsoft's way."""
    mod = ctx.mod
    flow = "".join((f'<span class="{c}">{E(t)}</span>' if c else f"<span>{E(t)}</span>") + ('<b aria-hidden="true"></b>' if i < len(T.FLOW) - 1 else "")
                   for i, (t, c) in enumerate(T.FLOW))
    dia = ('<figure class="diagram"><button class="zoom" type="button" data-src="shots/architecture.png" aria-label="How the deployment fits together">'
           '<img src="shots/architecture.png" alt="How the deployment fits together" loading="lazy"></button></figure>')
    need = table(["Party", "What it needs", "Who provides it"], [[f"<b>{E(a)}</b>", E(b), E(c)] for a, b, c in T.NEED])
    roles = "<p><b>Every role and permission</b></p>" + table(["Role", "On", "Who holds it, and why"], [[f"<b>{E(a)}</b>", E(b), et(c)] for a, b, c in T.ROLES])
    trouble = table(["What you see", "Why, and what to do"], [[f"<b>{E(a)}</b>", et(b)] for a, b in T.TROUBLESHOOT])
    old = ("<p>" + E(T.OLD_NAMES_LEAD) + "</p>" + table(["Earlier name", "What it does now"], [[f"<code>{E(a)}</code>", E(b)] for a, b in T.OLD_NAMES])
           + "<p>" + E(T.OLD_LINKS) + "</p>")
    tiles = "".join(f'<div><span class="big">{E(n)}</span><span>{E(t)}</span></div>' for n, t in T.COUNTS)
    cols = ('<div class="qcols"><div class="qcol add"><p class="vh">Added</p><ul>' + "".join(f"<li>{E(x)}</li>" for x in T.ADDED) + "</ul></div>"
            '<div class="qcol keep"><p class="vh">Stays exactly as it is</p><ul>' + "".join(f"<li>{E(x)}</li>" for x in T.KEPT) + "</ul></div></div>")
    rows = [[f"<b>{E(w[1])}</b>" + (' <span class="rectag">Recommended</span>' if w[0] == "template-portal" else ""), E(w[2]), E(w[3]), E(w[4])] for w in T.WAYS]
    drows = []
    for h in mod["content_hub"]:
        if not h or not h.get("solutions"):
            continue
        drows.append((ctx.when({"sources": [h["option"]]}),
                      [f"<b>{E(h['label'])}</b>", E(h["solutions"][0]) + " with its own data connector",
                       "Abstract fills " + ", ".join(f"<code>{E(t)}</code>" for t in h["tables"]) + ". Install the solution for its content; leave its connector disconnected."]))
    pages = '<div class="docs"><p class="vh">Microsoft\'s key pages</p><ul>' + "".join(f'<li><a href="{E(u)}" target="_blank" rel="noopener">{E(t)}</a></li>' for t, u in T.MS_PAGES) + "</ul></div>"
    return {"q-what": ("What this does", E(T.WHAT_SHORT), f'<div class="qflow">{flow}</div>{dia}'),
            "q-need": ("What you need", "", need + roles),
            "q-changes": ("What changes", "", f'<div class="facts big6">{tiles}</div>{cols}'),
            "q-deploy": ("How to deploy", "", note(f"<b>Recommended.</b> {E(T.RECOMMEND)}", "info") + table(["Way", "What it is for", "What you need", "How to undo"], rows)),
            "q-trouble": ("When something stops", "", trouble),
            "q-old": ("Earlier menus and links", "", old),
            "q-docs": ("Microsoft's documentation, and how this differs", "",
                       note(f"<b>The rule.</b> {E(T.ONE_PATH)}", "warn") + table(["Vendor", "Microsoft's own path", "This guide"], drows) + pages)}


# ---------------------------------------------------------------------------------------------------------------------
# Workbooks and reports, what lights up per vendor, best practice, identities
# ---------------------------------------------------------------------------------------------------------------------
WB_TABLES = re.compile(r"\b(AbstractEventLogs_CL|AbstractLake_CL|ASim[A-Za-z]+Logs|CommonSecurityLog|Syslog|SecurityEvent|AWSCloudTrail|AWSVPCFlow|"
                       r"OktaV2_CL|CrowdStrikeHostsV2_CL|CiscoUmbrella\w+_CL|SecurityIncident|SecurityAlert|DCRLogErrors|Usage)\b")
WB_HELP = "How to use the workbook: what each tab and each filter does, and how to read the tiles."


def _guide_words(text: str) -> str:
    """The workbooks' own words in the guide's house wording: the workbooks label each figure Measured (read from your
    workspace) or Modelled; the guide says read from, and keeps no leading comma left by a removed bold title."""
    text = re.sub(r"^[\s,;:.]+", "", text)
    text = re.sub(r"^Measured\.\s*", "", text)
    text = re.sub(r"\b(is|are) Measured\b", r"\1 read", text)
    text = re.sub(r"\bMeasured from\b", "Read from", text)
    text = re.sub(r"\bMeasured daily\b", "The daily", text)
    text = re.sub(r"\bat measured volume\b", "at this workspace's volume", text)
    text = re.sub(r"\bmeasured\b", "recorded", text)
    return re.sub(r"\bMeasured\b", "read from this workspace", text)


def workbook_tabs() -> list[dict]:
    """Each tab of the four Abstract workbooks: its workbook, label, what its guidance text says it shows, the tables its tiles
    read, and the group name of its items."""
    out = []
    for short, piece, wb in kql_ref.suite():
        links = next(i for i in wb["items"] if i["type"] == 11 and i.get("name") == "tabs")["content"]["links"]
        groups = {i["conditionalVisibility"]["value"]: i for i in wb["items"] if i["type"] == 12}
        for l in links:
            g = groups[l["subTarget"]]
            guide = next((x["content"]["json"] for x in g["content"]["items"] if x["type"] == 1 and x.get("name", "").startswith("g-")), "")
            what = re.sub(r"\*\*[^*]+\*\*\s*", "", guide, count=1)
            what = _guide_words(re.sub(r"[*`]", "", what)).strip() or WB_HELP
            out.append({"key": l["subTarget"], "label": l["linkLabel"], "workbook": short, "piece": piece, "group": g.get("name"),
                        "what": what, "tables": sorted(set(WB_TABLES.findall(json.dumps(g))))})
    return out


# Lab pictures of the tabs the Operations and Detection & Response workbooks kept from the earlier tabbed workbook.
WB_SHOT = {"case": "the-case", "sources": "sources-coverage", "health": "data-health", "activity": "security-activity",
           "detections": "detections-response", "workspaces": "compare-workspaces"}


# Lab pictures of the four workbooks (round 5, 2026-12-05), by tab key.
WB_SHOT_R5 = {"ingest": "wb-operations-data-arriving", "firing": "wb-detection-firing", "abstract": "wb-detection-abstract-side",
              "volume": "wb-cost-billable-volume", "scorecard": "wb-assessment-scorecard"}


def _shot_fig(ctx: Ctx, name: str, cap: str) -> str:
    src = SHOT_SRC / name
    if not src.is_file() or RETIRED_SHOTS.match(name):
        return ""
    ctx.shots[name] = src
    return (f'<figure class="shot"><button class="zoom" type="button" data-src="shots/{E(name)}" aria-label="{E(cap)}">'
            f'<img src="shots/{E(name)}" alt="{E(cap)}" loading="lazy"></button><figcaption>{E(cap)}</figcaption></figure>')


def lights_html(ctx: Ctx, h: dict) -> str:
    """What lights up for one vendor option: the solutions to install, the rule counts, the top rules, the rest, the gaps."""
    o = h["option"]
    s = vc.summary(o, h.get("content_ids") or [])
    table_names = ", ".join(f"<code>{E(t)}</code>" for t in h["tables"])
    sols = ", ".join(E(x) for x in h["solutions"]) or "none"
    out = [f"<p><b>Content hub solutions to install:</b> {sols}. Install the Content hub solutions installs them; by hand, install each from Content hub.</p>"]
    if s["rules"]:
        i = s["installed"]
        out.append(f"<p><b>Analytics rules.</b> Across Content hub, {s['rules']} rule templates read {table_names}: {s['yes']} work on the columns Abstract writes, "
                   f"{s['conditional']} also need something more (named per rule below), and {s['no']} filter on a column Abstract does "
                   f"not write. The solutions above carry {i['rules']} of them: {i['yes']} that work on the columns Abstract writes and {i['conditional']} that need something more.</p>")
    else:
        out.append(f"<p><b>Analytics rules.</b> No Microsoft rule template reads {table_names}.</p>")
    if s["top"]:
        rows = [[E(t["name"]), E(t["severity"]),
                 E(t["solution"]), E(t["needs"])] for t in s["top"]]
        out.append("<p><b>Top rules</b> that read the table directly, sorted by severity:</p>" + table(["Rule", "Severity", "Solution", "What it needs"], rows))
    k = s["kinds"]
    rest = [f"{k['hunting_query']['useful']} hunting queries", f"{k['workbook']['useful']} workbooks", f"{k['parser']['useful']} parsers"]
    out.append(f"<p><b>Also across Content hub:</b> {', '.join(rest)} read this table. In the solutions above: "
               f"{len(k['hunting_query']['installed'])} hunting queries, {len(k['workbook']['installed'])} workbooks and {len(k['parser']['installed'])} parsers.</p>")
    g = vc.gap(o, s)
    if g:
        out.append(f'<p class="qalt"><b>Gap.</b> {E(g)}</p>')
    return "".join(out)


def content_ref_parts(ctx: Ctx) -> dict[str, Part]:
    hub = [h for h in ctx.mod["content_hub"] if h and h.get("solutions")]
    tabs = workbook_tabs()
    rows = []
    for t in tabs:
        pic = (_shot_fig(ctx, f"r5-{WB_SHOT_R5[t['key']]}.webp", f"The {t['workbook']} workbook's tab {t['label']}.") if t["key"] in WB_SHOT_R5
               else "No picture")
        rows.append([f"<b>{E(t['workbook'])}</b>: {E(t['label'])}", E(t["what"]), ", ".join(f"<code>{E(x)}</code>" for x in t["tables"]) or "None", pic])
    names = [s for s, _, _ in kql_ref.suite()]
    wb = (f"<p>Four workbooks, linked to each other by the row of links at the top of each: {E(', '.join(names[:-1]))} and {E(names[-1])}, "
          f"with {len(tabs)} tabs between them. The filters at the top of each workbook apply to every tile on it.</p>"
          + table(["Workbook and tab", "What it shows", "Tables it reads", "Picture"], rows, cls="stack wrapcode")
          + f"<p>{ch(m.DEFENDER_NOTE)}</p>")
    vw = []
    for h in hub:
        ws = vc.workbooks_for(h["option"], h.get("content_ids") or [])
        if not ws:
            continue
        lis = "".join(f'<li>{E(w["name"])} ({E(w["solution"])})'
                      + ("" if w["verdict"] == "yes" else ": also reads columns Abstract does not fill, or another table") + "</li>" for w in ws)
        vw.append(expander(f"<span>{E(h['label'])}</span>", f'<ul class="qlist">{lis}</ul>', meta=count(len(ws), "workbooks")))
    vwb = ("<p>" + et("The Microsoft workbooks in the Content hub solutions each vendor installs that read the vendor's table. Content hub installs them as "
                      "templates: open one from Workbooks › Templates and save it.") + "</p>" + "".join(vw))
    lights = ("<p>Every count below comes from reading each Microsoft item's query against the columns Abstract writes for that vendor; none comes from running "
              "the rule. A rule that needs something more says what it needs.</p>"
              + "".join(expander(f"<span>{E(h['label'])}</span>", lights_html(ctx, h), meta=E(", ".join(h["tables"][:1])), eid=f"lights-{h['option']}")
                        for h in hub))
    best = '<ol class="qlist">' + "".join(
        f'<li>{et(T.BEST_PRACTICE[p["n"]])} <a href="{E(p["url"])}" target="_blank" rel="noopener">Microsoft Learn</a></li>' for p in vc.best_practice()) + "</ol>"
    pics = []
    for sid, title in (("content-hub", "Content hub"), ("content-connector", "The data connector"), ("content-rules", "Analytics"),
                       ("verify", "Logs"), ("app", "The Abstract app in Entra"), ("app-identity", "The identity that registers the app")):
        figs = "".join(_shot_fig(ctx, sh["path"].split("/", 1)[1], plain(sh["caption"])) for sh in ctx.steps[sid]["screenshots"] if sh["path"].startswith(W))
        if figs:
            pics.append(f'<p><b>{E(title)}</b></p><div class="figs">{figs}</div>')
    shots_part = "<p>The portal pictures the steps show, in one place.</p>" + "".join(pics)
    ids = table(["Identity", "Created when", "What it is granted", "Why"], [[f"<b>{E(a)}</b>", E(b), E(c), E(d)] for a, b, c, d in T.IDENTITIES])
    return _parts([("ref-workbook", "The Abstract workbooks", "Each workbook and tab, what it shows and the tables it reads.", wb),
                   ("ref-vendor-workbooks", "Microsoft's vendor workbooks", "The workbooks that read each vendor's table.", vwb),
                   ("ref-lights", "What lights up for each vendor", "The Content hub solutions to install, and what their rules need from your data.", lights),
                   ("ref-best", "Guidance for vendor content", f"{len(vc.best_practice())} points from Microsoft Learn.", best),
                   ("ref-identities", "Every identity the deployment creates", "What each identity is granted, and why.", ids),
                   ("ref-portal-shots", "In the portal", "Content hub, the data connector, analytics, logs and Entra, as they look once set up.", shots_part)])


PIECES = json.loads((m.SOLUTION.parent / "_pieces/azure-destination-sentinel-solution/catalog.json").read_text())


def deploy_btn(piece_id: str | None, label: str = "Deploy to Azure") -> str:
    p = next((x for x in PIECES["pieces"] if x["id"] == piece_id), None) if piece_id else None
    if not p:
        return ""
    return (f'<a class="btn ghost deploybtn" href="{E(p["button"])}" target="_blank" rel="noopener" '
            f'aria-label="{E(label)}: {E(p["label"])}">{E(label)}</a>')


def _plain_title(t: str) -> str:
    """A workbook tile's title in the guide's words: the house wording keeps lab words such as (measured) out of prose."""
    return _guide_words(re.sub(r"\s*\((?:measured|estimate)[^)]*\)", "", t, flags=re.I))


def _kql_item(it: dict) -> str:
    it = dict(it, title=_plain_title(it["title"]), what=_plain_title(it["what"]))
    tbl = ", ".join(f"<code>{E(t)}</code>" for t in it["tables"]) or "None: it reads its input stream"
    fld = ", ".join(f"<code>{E(f)}</code>" for f in it["fields"][:40]) + (f" and {len(it['fields']) - 40} more" if len(it["fields"]) > 40 else "")
    hit_label = "What a hit means" if it["kind"] in ("Analytics rule", "Hunting query") else "What a row means"
    body = (f'<p><b>What it {"detects" if it["kind"] == "Analytics rule" else "shows" if it["kind"] != "Transformation" else "does"}.</b> {et(it["what"])}</p>'
            + (f'<p><b>When it runs.</b> {et(it["schedule"])}</p>' if it.get("schedule") else "")
            + f"<p><b>Tables it reads.</b> {tbl}</p>"
            + (f"<p><b>Fields it uses.</b> {fld}</p>" if it["fields"] else "")
            + f'<p><b>{hit_label}.</b> {et(it["hit"])}</p><p><b>Tuning.</b> {et(it["tuning"])}</p>'
            + (f'<p class="deployrow">{deploy_btn(it["piece"])} <span class="muted small">Deploys this item on its own.</span></p>' if it.get("piece") else "")
            + code(it["kql"], "KQL").replace('class="codewrap"', 'class="codewrap kqlref"', 1))
    return expander(f"<span>{E(it['title'])}</span>", body, meta=f"{len(it['kql'].splitlines())} lines")


def kql_parts(ctx: Ctx) -> dict[str, Part]:
    tab_words = {t["group"]: (f"{t['workbook']}: {t['label']}", t["what"]) for t in workbook_tabs()}
    for short, wb_piece, _ in kql_ref.suite():
        tab_words[f"top-{wb_piece}"] = (f"{short}: filters at the top", "")
    g = kql_ref.all_items(tab_words)
    out = {}
    lede = {"Analytics rules": "Each rule installs switched off. Turn on the ones you want in Microsoft Sentinel, Analytics.",
            "Hunting queries": "Saved under Hunting. Run them from Microsoft Sentinel, Hunting, Queries.",
            "Parser": "A workspace function the hunting queries and the workbook call.",
            "Workbook queries": "Every tile and filter of the four Abstract workbooks, by workbook and tab.",
            "Transformations": "What each Data Collection Rule runs on the events Abstract sends: each vendor's and each family's rule, then the main rule."}
    for name, items in g.items():
        if name == "Workbook queries":
            tabs: dict[str, list] = {}
            for it in items:
                tabs.setdefault(it["tab"], []).append(it)
            body = "".join(expander(f"<span>{E(t)}</span>", "".join(_kql_item(i) for i in its), meta=f"{len(its)} queries") for t, its in tabs.items())
            body = f'<p class="deployrow">{deploy_btn("workbook")} <span class="muted small">Deploys the four workbooks and the parser two of them call.</span></p>' + body
        elif name == "Transformations":
            grp = {"vendor": "One vendor's rule", "family": "One family rule", "main": "The main rule"}
            parts: dict[str, list] = {}
            for it in items:
                parts.setdefault(grp[it["group"]], []).append(it)
            body = "".join(expander(f"<span>{E(k)}</span>", "".join(_kql_item(i) for i in v), meta=f"{len(v)} dataflows") for k, v in parts.items())
        else:
            body = "".join(_kql_item(i) for i in items)
        out["kql-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-")] = (name, f"{lede[name]} {len(items)} in all, each in full.", body)
    return out


def pieces_parts(ctx: Ctx) -> dict[str, Part]:
    groups = {g["id"]: g["label"] for g in PIECES["groups"]}
    rows: dict[str, list] = {}
    for p in PIECES["pieces"]:
        rows.setdefault(p["group"], []).append([f"<b>{E(p['label'])}</b>", et(p["what"]), et(p["needs"]), deploy_btn(p["id"])])
    body = ('<p>Each item of the solution is also a small template of its own, built from the same files as the full template. Its button opens the '
            "Azure portal with a short form: pick the workspace, check the values, Review + create. abstract-sentinel deploys the same templates, from sections 5 to 8 or with <code>abstract-sentinel deploy --items &lt;id&gt;</code>.</p>"
            + fig(ctx, {"path": W + "deploy-piece-form.webp", "caption": "The form a Deploy to Azure button opens, here for the Okta Data Collection Rule: the resource group and region, the Microsoft Sentinel workspace, and the item's own values with their defaults."})
            + "".join(expander(f"<span>{E(groups[g])}</span>", table(["Item", "What it deploys", "What must be there already", ""], r, cls="stack wrapcode"),
                               meta=count(len(r), "buttons")) for g, r in rows.items()))
    return {"pieces-all": ("Deploy one item", f"{len(PIECES['pieces'])} Deploy to Azure buttons, one for each item.", body)}


def all_parts_cache(ctx: Ctx) -> dict[str, Part]:
    if not hasattr(ctx, "_parts"):
        ctx._parts = all_parts(ctx)
    return ctx._parts


def all_parts(ctx: Ctx) -> dict[str, Part]:
    out: dict[str, Part] = {}
    for fn in (overview_parts, upkeep_parts, arm_parts, sources_parts, ingestion_parts, content_parts, connect_parts, reference_parts, content_ref_parts, kql_parts,
               pieces_parts):
        got = fn(ctx)
        assert not set(got) & set(out), set(got) & set(out)
        out.update(got)
    return out


STEP_PARTS = {   # step id -> [(part id, the cards it shows for)]
    "before": [("q-what", True), ("arm-before", {"method": TEMPLATE_CARDS})],
    "get-template": [("arm-commands", True)],
    "template-deploy": [("q-changes", True), ("arm-form", {"method": ["template-portal"]}), ("arm-first", True), ("arm-creates", True)],
    "template-outputs": [("arm-outputs", True)],
    "abstract-settings": [("connect-settings", True)],
    "abstract-destination": [("connect-destination", True)],
    "abstract-route": [("connect-routes", True), ("q-docs", True)],
}
REF_GROUPS = [   # id, title, one line, the parts inside
    ("r-methods", "The setup methods", "The four ways to build it, what each is for, what it needs and how to undo it.", ["q-deploy", "q-old"]),
    ("r-trouble", "When something stops", "What you see, why, and what to do.", ["q-trouble"]),
    ("r-upkeep", "Update, change or remove", "How to update, change a choice, remove an item or uninstall, and what each one keeps.", ["q-upkeep"]),
    ("r-changes", "What changes", "What the deployment adds, and what stays exactly as it is.", ["q-changes@all"]),
    ("r-template", "What the template can do for you", "The three template switches, each off until you choose it.", ["arm-optins"]),
    ("r-vendors", "Every vendor and table", "Each vendor option, the table it fills and the Microsoft solution that reads it.", ["sources-all", "sources-detail", "sources-hub"]),
    ("r-storage", "Ingestion and storage", "Storing each event once, Microsoft's ASIM tables, table plans and the data lake, families of vendors.", ["ing-store-once", "ing-asim", "ing-plans", "ing-families", "ing-destinations"]),
    ("r-content", "The Abstract content", "The parser, rules, workbooks, hunting queries, the connector tile, the playbooks and their API key.", ["content-items", "content-connectors", "content-playbooks"]),
    ("r-lights", "What lights up for each vendor", "The Microsoft solutions to install for each vendor, what their rules need, and Microsoft's guidance.", ["ref-lights", "ref-best"]),
    ("r-workbooks", "Workbooks and reports", "The four Abstract workbooks tab by tab, and Microsoft's workbooks for each vendor.", ["ref-workbook", "ref-vendor-workbooks"]),
    ("r-portal", "In the portal", "Content hub, the data connector, analytics, logs and Entra, as they look once set up.", ["ref-portal-shots"]),
    ("r-identities", "Identities and their roles", "Every identity the deployment creates, what it is granted and why.", ["ref-identities"]),
    ("r-destinations", "How many Abstract destinations, and Azure's limits", "One destination for each Data Collection Rule.", ["connect-count"]),
    ("r-scenarios", "Scenarios", "What the deployment does with what you already have.", ["arm-scenarios"]),
    ("r-files", "Every file", "What each file is, where it goes and the step that uses it.", ["ref-files"]),
    ("r-settings", "Every setting", "Each parameter of the template, grouped by the form tab that sets it.", ["ref-settings"]),
]


# Web edition only: the full queries and the Deploy to Azure buttons (the PDF edition keeps REF_GROUPS).
WEB_REF_GROUPS = [
    ("r-pieces", "Deploy one item", "A Deploy to Azure button for every vendor, family rule, analytics rule, hunting query, the workbook, each playbook, "
     "Content hub solutions and the Abstract destination.", ["pieces-all"]),
    ("r-kql", "Every query, in full", "Each analytics rule, hunting query, the parser, every workbook query and every transformation, with what it does, "
     "the tables and fields it reads, and tuning.", ["kql-analytics-rules", "kql-hunting-queries", "kql-parser", "kql-workbook-queries", "kql-transformations"]),
]


def reference_parts(ctx: Ctx) -> dict[str, Part]:
    mod = ctx.mod
    title = {s["id"]: _title(s) for s in mod["steps"]}
    cats: dict[str, list] = {}
    nfiles = 0
    for fid, meta in mod["files"].items():
        if NO_PS.search(fid):   # off the page with the PowerShell route; still in the model, the repo and the zip
            continue
        nfiles += 1
        used = ", ".join(f'<a href="#s-{E(s)}">{et(title[s])}</a>' for s in meta["used_by"] if s not in PAGE_HIDDEN_STEPS) or "Reference"
        where = et(meta["where"]["portal"]) if isinstance(meta.get("where"), dict) and not re.search(r"Not used|az |New-Az|PowerShell", meta["where"]["portal"]) else "With the Azure CLI or PowerShell commands of its step"
        if meta.get("assembled"):
            name = f"<b>{E(fid)}</b><br><span class=\"muted small\">Built for your choices in the step that uses it</span>"
        else:
            name = f'<a class="dl" href="files/{E(fid)}" download>{E(fid)}</a><br><span class="muted small">{meta["bytes"]:,} bytes</span>'
        cats.setdefault(meta["category"], []).append([name, et(safe_text(meta["what"])), where, used])
    catname = lambda c: c.replace("-", " ").capitalize()  # noqa: E731
    files = ('<p><a class="btn" href="files/abstract-sentinel-files.zip" download>Download every file as one zip</a></p>'
             + "".join(expander(f"<span>{E(catname(c))}</span>", table(["File", "What it is", "Where it goes", "Step"], rows, cls="stack wrapcode"), meta=count(len(rows), "files"))
                       for c, rows in sorted(cats.items())))
    settings = settings_ref.settings("azure-destination-sentinel-solution")
    groups: dict[str, list] = {}
    for s in settings:
        tab = s.form[0].split(" › ")[0] if s.form else "Parameters file"
        d = safe_text(s.description)
        groups.setdefault(tab, []).append([f"<code>{E(s.name)}</code><br><span class=\"muted small\">{E(s.type)}</span>",
                                           "<br>".join(et(f) for f in s.form) or "Not on the form", f"<code>{E(s.default if s.default != '' else 'empty')}</code>", et(d)])
    sett = "".join(expander(f"<span>{E(g)}</span>", table(["Parameter", "On the form", "Default", "What it does"], rows, cls="stack wrapcode"), meta=count(len(rows), "settings"))
                   for g, rows in groups.items())
    ctx.nfiles, ctx.nsettings = nfiles, len(settings)
    return _parts([("ref-files", "Every file", "What each file is, where it goes and the step that uses it.", files),
            ("ref-settings", "Every setting", "Each parameter of the template, grouped by the form tab that sets it.", sett)])


# ---------------------------------------------------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------------------------------------------------
def _logo(name: str) -> str:
    svg = (LOGOS / f"abstract-logo-{name}.svg").read_text()
    svg = re.sub(r"<\?xml[^>]*\?>", "", svg)
    return re.sub(r'\bid="([^"]+)"', lambda mt: f'id="{name}-{mt.group(1)}"', re.sub(r"url\(#([^)]+)\)", lambda mt: f"url(#{name}-{mt.group(1)})", svg)).replace(
        "<svg ", '<svg class="logo" role="img" aria-label="Abstract Security" ', 1)


TEAL_TEXT = "#006B4F"   # the one teal for text and small marks on white (6.6:1); #01E69D stays for fills and bars


def kit_css() -> str:
    """The kit's two sheets as this page uses them: no dark-theme block (the page has one theme), no handwritten-font
    rules (the page has no handwritten aside), one teal for text, and JetBrains Mono NL from the files beside the page."""
    css = (KIT / "guide.css").read_text() + (KIT / "theme.css").read_text()
    css = re.sub(r":root\[data-theme=\"dark\"\]\s*\{.*?color-scheme:dark\}", "", css, flags=re.S)
    css = re.sub(r"[^{}\n]*:root\[data-theme=\"dark\"\][^{}]*\{[^{}]*\}", "", css)
    css = re.sub(r"[^{}\n]*\{[^{}]*Caveat Brush[^{}]*\}", "", css)
    css = re.sub(r"#007A52|#3BF0B5", TEAL_TEXT, css, flags=re.I)
    faces = "".join(f'@font-face{{font-family:"JetBrains Mono NL";font-weight:{w};font-style:normal;font-display:swap;src:url(fonts/{f}) format("woff2")}}'
                    for w, f in MONO_FILES.items())
    faces += "".join(f'@font-face{{font-family:"{fam}";font-weight:{w};font-style:normal;font-display:swap;src:url(fonts/{f}) format("woff2")}}'
                     for (fam, w), f in BARLOW_FILES.items())
    return faces + css.replace('--mono:"JetBrains Mono",', '--mono:"JetBrains Mono NL",')

def render(ctx: Ctx) -> str:
    flow, ids = render_flow(ctx)
    data = {"param_map": ctx.mod["param_map"], "default": ctx.default, "labels": {c["value"]: c["label"] for qq in ctx.mod["questions"] for c in qq.get("choices", [])},
            "steps": [{"id": s["id"], "when": step_core(ctx.mod, s), "title": title_for(s, ""), "titles": {k: title_for(s, k) for k in T.TITLES.get(s["id"], {})}} for s in ctx.mod["steps"] if s["id"] != "verify" and s["id"] not in PAGE_HIDDEN_STEPS],
            "cards": {meth: h for meth, h, _t, _l in T.CARDS}, "old": T.OLD_METHODS, "oldHash": T.OLD_HASHES,
            "srcLabels": {c["value"]: c["label"] for c in ctx.mod["questions"][1]["choices"]},
            "extras": [[k, on, name] for k, on, name in T.EXTRAS], "templated": m.TEMPLATED, "catchall": m.CATCH_ALL,
            "identity": m.APP_IDENTITY, "vendor": m.VENDOR_ACCOUNT, "client": m.APP_CLIENT, "app": arm.APP, "sep": m._SEP, "folder": FOLDER, "fallback": FALLBACK_ON,
            "moved": OLD_ANCHORS}
    css = kit_css() + (HERE / "page.css").read_text() + (HERE / "printbook.css").read_text()
    js = (HERE / "applies.js").read_text() + (HERE / "page.js").read_text() + (HERE / "printbook.js").read_text()
    pb_btn, pb_panel = printbook(printbook_cfg())
    head = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{E(T.TITLE)}: setup playbook</title>"
            '<meta name="description" content="Set up Abstract Security for Microsoft Sentinel: pick how you set it up, then follow the numbered steps for that method. Every file and setting is in the Reference.">'
            f'<style>{css}</style></head>')
    top = ('<body><div class="ann">Setup playbook · <b>Pick a method, then follow its steps</b> · <a href="#steps">Go to the steps</a></div>'
           f'<header class="top"><div class="wrap topin"><a class="brand" href="#top" aria-label="Back to the top">{_logo("white")}</a>'
           '<span class="for">Microsoft Sentinel</span><div class="topact">'
           f'<a class="btn ghost" href="#reference">Reference</a>{pb_btn}'
           "</div></div></header><main id=\"top\">")
    hero = ('<section class="hero onehero"><div class="wrap"><p class="eyebrow">Setup playbook · Microsoft Sentinel</p>'
            '<h2>Abstract Security for <span class="bar">Microsoft Sentinel</span></h2>'
            f'<p class="lede">{E(T.WHAT)}</p></div></section>')
    pick = f'<div class="wrap pickwrap">{quick_terms(chooser(ctx))}</div>'
    foot = ('</main><dialog id="lightbox"><button class="close" type="button">Close</button><img alt=""></dialog>'
            '<footer class="foot"><div class="wrap">Abstract Security · Abstract Security for Microsoft Sentinel · setup playbook</div></footer>'
            + pb_panel +
            f'<script type="application/json" id="wt-data">{json.dumps(data, separators=(",", ":")).replace("</", "<\\/")}</script><script>{js}</script></body></html>')
    del ids
    return head + top + hero + pick + flow + foot


# ---------------------------------------------------------------------------------------------------------------------
# Export PDF (printbook.js, printbook.css), shared with the Sentinel Discovery page
# ---------------------------------------------------------------------------------------------------------------------
def printbook(cfg: dict) -> tuple[str, str]:
    """The header button, and the panel, the book's container and its data. cfg: title, eyebrow, lede, site, methods
    [{id, key, label, line}], sections [{id, label, line, ids}], pdfs [(label, href)], flow, check, marker."""
    ms = "".join(f'<label class="pbopt"><input type="checkbox" name="pbm" value="{E(x["id"])}"{" checked" if i == 0 else ""}>'
                 f'<div><b>{E(x["label"])}</b><span>{E(x["line"])}</span></div></label>' for i, x in enumerate(cfg["methods"]))
    ss = "".join(f'<label class="pbopt"><input type="checkbox" name="pbs" value="{E(x["id"])}">'
                 f'<div><b>{E(x["label"])}</b><span>{E(x["line"])}</span></div></label>' for x in cfg["sections"])
    ready = "".join(f'<li><a href="{E(h)}" download>{E(t)}</a></li>' for t, h in cfg["pdfs"])
    cfg = json.loads(_words(json.dumps(cfg)))   # the book's own words follow the house wording too
    data = {k: cfg[k] for k in ("title", "eyebrow", "lede", "site", "methods", "sections", "flow", "check", "marker")}
    data["sectionKicker"] = "Reference"
    panel = ('<dialog id="pbpanel" aria-label="Export PDF"><div class="pbin"><button type="button" class="pbclose">Close</button>'
             '<h2>Export PDF</h2><p class="pblead">Tick what goes in the PDF. The page then shows exactly that, and Save as PDF prints it '
             '(in the print window, choose Save as PDF as the destination).</p>'
             f'<fieldset><legend>Methods</legend>{ms}</fieldset>'
             + (f'<fieldset><legend>Also include</legend>{ss}</fieldset>' if ss else "")
             + '<div class="pbacts"><button type="button" class="btn" data-pb-go="print">Save as PDF</button>'
             '<button type="button" class="btn ghost" data-pb-go="preview">Show it on the page</button><span id="pbcount"></span></div>'
             + (f'<div class="pbready"><p>Ready-made PDFs</p><ul>{ready}</ul></div>' if ready else "")
             + "</div></dialog>"
             '<div class="pbbar"><span>The PDF, as it will print</span><button type="button" class="btn" data-pb-print>Save as PDF</button>'
             '<button type="button" class="btn ghost" data-pb-open>Change what is in it</button><button type="button" class="btn ghost" data-pb-back>Back to the guide</button></div>'
             '<div id="printbook"></div>'
             f'<script type="application/json" id="pb-data">{json.dumps(data, separators=(",", ":")).replace("</", "<\\/")}</script>')
    return '<button type="button" class="btn ghost" data-pb-open>Export PDF</button>', panel


PRINT_SECTIONS = [   # the walkthrough's optional sections: id, title, one line, the Reference groups they print
    ("trouble", "When something stops", "What you see, why, and what to do.", ["r-trouble"]),
    ("ref", "Reference", "Every file, every setting, every vendor and table, and the rest of the Reference.",
     [g[0] for g in REF_GROUPS if g[0] != "r-trouble"]),
    ("one", "Deploy one item", "A Deploy to Azure button for every item, with what it deploys and needs.", ["r-pieces"]),
    ("kql", "Every query, in full", "Each analytics rule, hunting query, parser, workbook query and transformation. Long.", ["r-kql"]),
]
PDF_DIR = "pdf"
PDF_ALL = "abstract-sentinel-all-methods.pdf"


def pdf_name(h: str) -> str:
    return f"abstract-sentinel-{h}.pdf"


def ready_pdfs() -> list[tuple[str, str, list[str], list[str]]]:
    """The ready-made PDFs: file name, label, the methods and the sections each holds."""
    out = [(pdf_name(h), t, [h], ["trouble"]) for _m, h, t, _l in T.CARDS]
    return out + [(PDF_ALL, "All four methods", [c[1] for c in T.CARDS], ["trouble"])]


def printbook_cfg() -> dict:
    return {"title": "Abstract Security for Microsoft Sentinel", "eyebrow": "Setup playbook · Microsoft Sentinel", "lede": T.WHAT,
            "site": PUBLIC_SITE, "methods": [{"id": h, "key": meth, "label": t, "line": line} for meth, h, t, line in T.CARDS],
            "sections": [{"id": i, "label": t, "line": line, "ids": ids} for i, t, line, ids in PRINT_SECTIONS],
            "pdfs": [(lab, f"{PDF_DIR}/{f}") for f, lab, _m, _s in ready_pdfs()],
            "flow": "#steps .flow", "check": "#check", "marker": "[data-when]"}


# where the anchors of the old chapter views and quick start parts now live, so an old link still lands
OLD_ANCHORS = {"quick": "top", "view-quick": "top", "q-steps": "steps", "q-routes": "connect-routes", "q-check": "check", "q-done": "check",
               "arm": "s-template-deploy", "sources": "r-vendors", "ingestion": "r-storage", "content": "r-content",
               "connect": "s-abstract-settings", "verify": "check", "verify-run": "check", "byhand": "s-workspace"}



def visible_text(page: str) -> str:
    t = re.sub(r"<(script|style|pre|code)\b.*?</\1>", " ", page, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return html.unescape(t)


# Customer words for three internal ones (round 3), as the portal form says them: "Vendor tables", "Family rules",
# "vendor-table route". Applied to visible text only: never inside code, pre, script or style, never in a tag or an
# attribute, so parameter names (laneFamilies, matchLaneKey), outputs and file paths (lanes/<vendor>.dataflow.json) stay.
CUSTOMER_WORDS = [
    (r"\bthe catch-all into AbstractEventLogs_CL", "the default dataflow into AbstractEventLogs_CL"),
    (r"\ba family lane writes\b", "a family rule's vendor-table route writes"),
    (r"\blane[- ]family rules\b", "family rules"), (r"\blane[- ]family rule\b", "family rule"),
    (r"\bLane families\b", "Family rules"), (r"\blane families\b", "families"),
    (r"\bLane family\b", "Family"), (r"\blane family\b", "family"),
    (r"\bvendor[- ]lanes\b", "vendor tables"), (r"\bvendor[- ]lane\b", "vendor-table route"),
    (r"\bLane dataflow\b", "Vendor-table dataflow"), (r"\bLanes\b", "Vendor-table routes"), (r"\bLane\b", "Vendor-table route"),
    (r"\blanes\b", "vendor-table routes"), (r"\blane\b", "vendor-table route"),
    (r"\bthe catch-all\b", "the AbstractEventLogs_CL dataflow"), (r"\bcatch-all\b", "AbstractEventLogs_CL dataflow"),
    (r"\bthe data plane\b", "the Azure resources"), (r"\bdata plane\b", "Azure resources"),
]
INTERNAL_WORDS = re.compile(r"\blanes?\b|catch-all|data plane", re.I)
# House wording: never "only", "first" or "best" in what a reader sees. The build refuses a page that has one (gate): the sentence is
# then rewritten where it is written, or, for quoted text, given its own line in reworded.py. Names of content the solution
# deploys, and labels the portal shows, keep their wording: they are what the reader looks for.
DEPLOYED_NAMES = ["Sources stored only in the Abstract table", "Azure resources only", "Content only", "Single tenant only", "Watchlists (definitions only)"]
PLAIN_GATE = re.compile(r"\b(only|first|best)\b", re.I)


def _protect(text: str, fn) -> str:
    """fn on the text with the deployed names held out of it."""
    keep = {}
    for i, n in enumerate(DEPLOYED_NAMES):
        if n in text:
            keep[f"\x00{i}\x00"] = n
            text = text.replace(n, f"\x00{i}\x00")
    text = fn(text)
    for k, n in keep.items():
        text = text.replace(k, n)
    return text


def customer_words(page: str) -> str:
    """The page with the internal words replaced in visible text nodes only."""
    out, pos = [], 0
    skip = re.compile(r"<(script|style|pre|code)\b.*?</\1>|<a class=\"dl\".*?</a>|<[^>]+>", re.S)
    for mt in skip.finditer(page):
        out.append(_words(page[pos:mt.start()]))
        out.append(mt.group(0))
        pos = mt.end()
    out.append(_words(page[pos:]))
    return "".join(out)


def _words(text: str) -> str:
    for rx, to in CUSTOMER_WORDS:
        text = re.sub(rx, to, text)
    return _protect(text, _plain)


def _plain(text: str) -> str:
    """The quoted sentences a person reworded (reworded.py), matched whole, as the page escapes them."""
    for old, new in REWORDED:
        for q in (True, False):
            e = html.escape(old, quote=q)
            if e in text:
                text = text.replace(e, html.escape(new, quote=q))
    return text


def gate(page: str) -> list[str]:
    hits = []
    s = visible_text(re.sub(r"<a class=\"dl\".*?</a>", " ", page, flags=re.S))   # a file name is a name, not wording
    for n in DEPLOYED_NAMES:
        s = s.replace(n, " ")
    for rx in (BANNED, INTERNAL_WORDS, PLAIN_GATE):
        for mt in rx.finditer(s):
            hits.append(s[max(0, mt.start() - 60):mt.end() + 40].replace("\n", " "))
    return hits


NO_VENDOR = "no-vendor"


def assembled(mod: dict, out: Path) -> None:
    """The files that depend on the vendor, built for one vendor at a time for the by-hand path:
    files/assembled/<vendor>/ holds the rule file(s) and the content files that name the vendor lanes."""
    base = out / "files/assembled"
    if base.exists():
        shutil.rmtree(base)
    fills = [fid for fid, meta in mod["files"].items() if meta.get("page_fills")]
    for c in mod["questions"][1]["choices"]:
        a = copy.deepcopy(mod["default_answers"])
        a["sources"] = [c["value"], m.CATCH_ALL] if c["value"] != m.CATCH_ALL else [m.CATCH_ALL]
        params = m.params_for(a, mod["param_map"])
        rules = m.assemble_rules(params, mod["assembly"])
        d = base / (c["value"] if c["value"] != m.CATCH_ALL else NO_VENDOR)
        vals = m.content_values(params, mod["assembly"])
        for fid in fills:   # the content files that name the vendor lanes, filled for this vendor
            (d / fid).parent.mkdir(parents=True, exist_ok=True)
            (d / fid).write_text(m.fill_text(fid, (out / "files" / fid).read_text(), vals, params["enabledAnalyticsRules"]))
        if c["value"] == m.CATCH_ALL:
            continue
        for name, flows in rules.items():
            p = d / "abstract-dcr.template.json" if name == "abstract-dcr" else d / f"rules/family/{name}.template.json"
            if name == "abstract-dcr" and c["family_only"]:
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(m.dcr_template(flows, name), indent=2) + "\n")


def final(ctx: Ctx) -> str:
    """The page as published: rendered, then the customer words applied."""
    return customer_words(render(ctx))


def build(out: Path = OUT, strict: bool = True) -> dict:
    mod = model()
    ctx = Ctx(mod)
    page = final(ctx)
    hits = gate(page)
    if hits and strict:
        raise SystemExit("house wording gate:\n  " + "\n  ".join(dict.fromkeys(hits)))
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page)
    shots = out / "shots"
    if shots.exists():
        shutil.rmtree(shots)
    shots.mkdir()
    for name, src in ctx.shots.items():
        shutil.copyfile(src, shots / name)
    shutil.copyfile(m.SOLUTION / "diagram.png", shots / "architecture.png")
    (out / "fonts").mkdir(exist_ok=True)
    for f in [*MONO_FILES.values(), *BARLOW_FILES.values(), *FONT_LICENCES]:
        shutil.copyfile(KIT / "fonts" / f, out / "fonts" / f)
    assembled(mod, out)
    z = out / "files/abstract-sentinel-files.zip"
    z.unlink(missing_ok=True)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted((out / "files").rglob("*")):
            if p.is_file() and p != z:
                zi = zipfile.ZipInfo(f"{FOLDER}/{p.relative_to(out / 'files').as_posix()}", date_time=(2026, 12, 3, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                zf.writestr(zi, p.read_bytes())
    stats = {"methods": {meth: len(flow_ids(mod, dict(ctx.default, method=meth))) for meth in CARD_METHODS}, "steps": len(mod["steps"]), "files": len(mod["files"]), "fields": ctx.fields,
             "settings": getattr(ctx, "nsettings", 0), "shots": sorted(ctx.shots), "removed": sorted(set(ctx.removed)), "gate": hits,
             "bytes": len(page.encode())}
    (HERE / "page_stats.json").write_text(json.dumps(stats, indent=1) + "\n")
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--loose", action="store_true", help="write the page even when the wording gate finds something, and list it")
    a = ap.parse_args(argv)
    s = build(a.out, strict=not a.loose)
    print(json.dumps({k: v for k, v in s.items() if k != "shots"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
