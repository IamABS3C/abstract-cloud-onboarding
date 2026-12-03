"""The Sentinel setup playbook: docs/public/sentinel-walkthrough/index.html, rendered from walkthrough.json.

    python -m tools.sentinel_walkthrough.page            # index.html, shots/, files/assembled/, the zip of every file
    python -m tools.sentinel_walkthrough.pdf_edition     # the PDF edition, from the same content

A quick start that holds every upfront fact, then eight chapters (guide pattern of the house playbooks). The page is
static HTML with every expander closed; page.js filters the quick start by the reader's method, vendors and the three
template opt-ins, and reads correctly with no choice made (the Deploy to Azure form, Check Point). A command block or
query is printed only when blocks.block_ok / query_ok finds its proof; the build stops on a block it would have to
print without one, and on any wording the house rules ban.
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
from tools.sentinel_playbook import settings_ref
from tools.sentinel_walkthrough import blocks, model as m, page_text as T

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "docs/public/sentinel-walkthrough"
PUBLIC = REPO / "docs/public"
KIT = HERE / "kit"
LOGOS = REPO / "docs/public/brand"
E = html.escape
FONTS = ("https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600;700"
         "&family=Barlow+Semi+Condensed:wght@600;700;800&display=swap")
# JetBrains Mono NL (no ligatures) is served beside the page: fonts/*.woff2, converted from the kit's OFL files.
MONO_FILES = {400: "JetBrainsMonoNL-Regular.woff2", 500: "JetBrainsMonoNL-Medium.woff2", 700: "JetBrainsMonoNL-Bold.woff2"}
# Everything the page links is beside it on the public site, or on one of these public hosts.
PUBLIC_SITE = "https://iamabs3c.github.io/abstract-cloud-templates/sentinel-walkthrough/"
ALLOWED_HOSTS = {"learn.microsoft.com", "portal.azure.com", "fonts.googleapis.com", "fonts.gstatic.com"}
FOLDER = "abstract-manual"   # the one folder the zip unpacks to; every command reads its files from it
EXPOSED = {"method", "sources", "options.workspace", "options.appMode", "options.installContentHub", "options.createDestination"}
METHOD_TAB = {"template-portal": "Form", "template-cli": "Azure CLI", "template-powershell": "PowerShell", "bicep": "Bicep",
              "manual-portal": "Portal", "manual-cli": "Azure CLI", "manual-powershell": "PowerShell"}
FALLBACK = {"template-powershell": "template-cli", "manual-powershell": "manual-cli", "bicep": "template-cli"}
# quick start stage -> the model phases it holds
STAGES = [
    ("Prepare", ["Prepare"], "plan", "you are signed in with the rights the setup needs, and the Abstract app exists or the template is set to register it."),
    ("Build the Azure side", ["Azure resources", "Tables and mappings", "Data collection rules"], "build",
     "the rule abstract-dcr exists with its tables, and you have the endpoint, the rule ID and the stream name."),
    ("Install the content", ["Content"], "build", "Microsoft Sentinel shows the Abstract parser, rules, hunting queries and workbooks you chose."),
    ("Connect Abstract", ["Connect Abstract"], "route", "Abstract shows the destination after Validate passes, and each source is routed to it."),
    ("Verify", ["Verify"], "prove", "each table you chose returns Abstract rows, and DCRLogErrors returns none.")]
STEP_CHAPTER = {"Prepare": "arm", "Azure resources": "arm", "Tables and mappings": "sources", "Data collection rules": "byhand",
                "Content": "content", "Connect Abstract": "connect", "Verify": "verify"}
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
_SWAPS = [
    (r"appears a few minutes after Microsoft Sentinel is switched on\. On a brand-new workspace, if the deployment", "appears shortly after Microsoft Sentinel is switched on. If the deployment"),
    (r"This role lets the Abstract app send events through this rule and nothing else; it cannot read data or change the rule\.",
     "Monitoring Metrics Publisher on this rule is the only role the app needs. Its only data actions are Metrics/Write and Telemetry/Write; it has no action to read log data or change the rule."),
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
     "it holds your choices, and only the values that differ from the template's defaults"),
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
        lead, segs = m.split_path(mt.group(0))
        return lead + '<span class="where inl">' + '<span class="sep" aria-hidden="true"></span>'.join(f"<span>{x}</span>" for x in segs if x) + "</span>"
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
    return " ".join(s for s in sentences(text) if not BANNED.search(plain(s)))


def safe_blocks(fragment: str) -> str:
    """Top-level blocks of a model HTML fragment (advanced detail), minus any block the house rules would refuse."""
    parts = re.findall(r"<(p|ol|ul|pre)\b[^>]*>.*?</\1>", fragment, re.S)
    out = []
    for mt in re.finditer(r"<(p|ol|ul)\b[^>]*>.*?</\1>", fragment, re.S):
        blk = mt.group(0)
        if "<pre" in blk or BANNED.search(plain(re.sub(r"<[^>]+>", " ", blk))):
            continue
        out.append(ch(blk))
    del parts
    return "".join(out)


# ---------------------------------------------------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------------------------------------------------
def page_default(mod: dict) -> dict:
    a = copy.deepcopy(mod["default_answers"])
    a["sources"] = ["csl-cef", m.CATCH_ALL]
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
    def __init__(self, mod: dict, pdf: bool = False):
        self.mod, self.pdf = mod, pdf
        self.default = page_default(mod)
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


def expander(title: str, body: str, meta: str = "", attrs: str = "", cls: str = "qgroup", eid: str = "") -> str:
    m_ = f'<span class="qcount">{meta}</span>' if meta else ""
    i = f' id="{E(eid)}"' if eid else ""
    return f'<details class="{cls}"{i}{attrs}><summary>{title}{m_}</summary><div class="qmb">{body}</div></details>'


def tags(notes: list[str]) -> str:
    names = list(dict.fromkeys(n.split(":")[0] for n in notes))
    return f'<span class="opt">Only with {E(names[0])}</span>' if names else ""


def link(view: str, anchor: str, text: str, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<a{c} href="#{E(anchor or view)}">{E(text)}</a>'


def fig(ctx: Ctx, shot: dict) -> str:
    src = PUBLIC / shot["path"]
    if not src.is_file() or src.name.startswith("form-"):   # the form's pictures sit with the form, tab by tab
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
        clicks = [c for c in v["clicks"] if not DROP_CLICK.search(c)]
        if meth in m.TEMPLATED and step["id"] == "abstract-settings":   # the by-hand guide names its own app; a template deployment has another
            clicks = [c.replace("<code>abstract-sentinel-destination</code>", TEMPLATE_APP) for c in clicks]
        out.append('<ol class="qacts">' + "".join(f"<li>{ch(c)}</li>" for c in clicks) + "</ol>")
    nt = v.get("note", "")
    if nt and "checkpoint.parameters.json" not in nt and not BANNED.search(nt):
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
                        "<span>The main rule with the catch-all only. For several vendors on one rule, use the ARM template: it assembles the rule for any combination.</span></li>")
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


def step_detail(ctx: Ctx, step: dict, group: list[str], shots: bool = True) -> str:
    """The full step for a chapter: why, the variants, screenshots, downloads, more detail."""
    out = [f'<p class="lead2">{why_html(step)}</p>']
    td = step.get("template_does")
    body = step_tabs(ctx, step, group)
    if step["id"] == "before":
        body = "<p><b>The files</b></p>" + files_home() + "<p><b>Sign in and settings</b></p>" + body
    if step["id"] == "template-parameters":
        body = params_help(ctx)
    if step["id"] == "abstract-settings" and any(g in m.TEMPLATED for g in group):
        out.append(expander("After the Deploy to Azure form: collect the six values", six_values(ctx), cls="qmore2"))
    if step.get("done_extra") and any(g in m.TEMPLATED for g in group):
        body += f"<p class=\"qalt\">{et(step['done_extra']['text'])}</p>"
    if td and any(g in m.TEMPLATED for g in group):
        out.append(expander("If the template does this step", template_does_html(ctx, step), cls="qmore2"))
        out.append("<p><b>If you do it yourself</b></p>")
    out.append(body)
    if shots:
        figs = "".join(fig(ctx, s) for s in step.get("screenshots") or [])
        if figs:
            out.append(expander("Screenshots", f'<div class="figs">{figs}</div>', cls="qmore2"))
    dl = downloads(ctx, step, None)
    if dl:
        out.append("<p><b>Files for this step</b></p>" + dl)
    adv = safe_blocks(step.get("advanced") or "")
    if adv:
        out.append(expander("More detail", adv, cls="qmore2"))
    return "".join(out)


def _shot_fits(shot: dict, group: list[str]) -> bool:
    templated = any(g in m.TEMPLATED for g in group)
    return ("sentinel-arm" in shot["path"]) == templated or "sentinel-manual" in shot["path"] and not templated or templated


def step_card(ctx: Ctx, step: dict, group: list[str], n: str = "") -> str:
    """A step as a closed expander in a chapter."""
    notes = ctx.notes(step["applies_when"])
    title = f'{E(n)} {et(_title(step))}' if n else et(_title(step))
    return expander(f"<span>{title}</span>{tags(notes)}", step_detail(ctx, step, group), eid=f"s-{step['id']}",
                    meta=E(" · ".join(dict.fromkeys(METHOD_TAB.get(x, "Every method") for x in step_methods(step, group)))))


def _title(step: dict) -> str:
    t = step["title"]
    return t[0].upper() + t[1:]


# ---------------------------------------------------------------------------------------------------------------------
# Quick start
# ---------------------------------------------------------------------------------------------------------------------
def chooser(ctx: Ctx) -> str:
    mod = ctx.mod
    methods = {c["value"]: c for c in mod["questions"][0]["choices"]}
    way = {w[0]: w for w in T.WAYS}

    def radio(v):
        chk = " checked" if v == ctx.default["method"] else ""
        rec = ' <em>Recommended</em>' if v == "template-portal" else ""
        return f'<label class="pick"><input type="radio" name="method" value="{v}"{chk}><span>{E(way[v][1])}{rec}</span></label>'

    groups = (f'<div class="pickgroup"><b>ARM template</b>{"".join(radio(v) for v in m.TEMPLATED)}</div>'
              f'<div class="pickgroup"><b>By hand</b>{"".join(radio(v) for v in m.MANUAL)}</div>')
    srcs = "".join(f'<label class="pick chip"><input type="checkbox" name="source" value="{E(c["value"])}"{" checked" if c["value"] in ctx.default["sources"] else ""}>'
                   f'<span>{E(c["label"])}</span></label>' for c in mod["questions"][1]["choices"] if c["value"] != m.CATCH_ALL)
    opts = []
    for qid, on in (("appMode", "CreateWithScript"), ("installContentHub", True), ("createDestination", True)):
        q = next(q for q in mod["questions"] if q["id"] == qid)
        lab = {"appMode": "Register the Abstract app", "installContentHub": "Install the Content hub solutions", "createDestination": "Create the Abstract destinations"}[qid]
        opts.append(f'<label class="pick"><input type="checkbox" name="opt" value="{qid}"><span>{E(lab)}</span></label>')
    del methods
    return ('<section class="chooser" id="chooser" aria-label="Your setup"><p class="kicker">Your setup</p>'
            '<p class="chlead">Pick how you deploy and which vendors you send. The steps and files below follow your choices. With nothing picked, '
            'the guide shows the Deploy to Azure form with CEF sources selected (for example Check Point, which arrives as CEF).</p>'
            f'<fieldset><legend>How you deploy</legend><div class="pickrow">{groups}</div></fieldset>'
            '<fieldset><legend>Workspace</legend><div class="pickrow">'
            '<label class="pick"><input type="radio" name="workspace" value="new" checked><span>Create a new one</span></label>'
            '<label class="pick"><input type="radio" name="workspace" value="existing"><span>Use an existing one</span></label></div></fieldset>'
            f'<fieldset><legend>Vendors Abstract sends</legend><div class="pickrow chips">{srcs}</div>'
            '<p class="muted small">Everything else lands in AbstractEventLogs_CL, always.</p></fieldset>'
            f"<fieldset{ctx.when({'method': m.TEMPLATED})} id=\"optins\"><legend>Let the template also</legend><div class=\"pickrow\">{''.join(opts)}</div></fieldset>"
            '<p class="chfoot"><span id="chsaved">Your choices are kept in this browser.</span> <button type="button" class="linkbtn" id="chreset">Reset</button></p></section>')


def quick_step(ctx: Ctx, step: dict) -> str:
    """One model step inside a quick start stage: title, why, and the way for the chosen method, closed."""
    ms = [x for x in ctx.mod["methods"] if x in step["do"]] if "*" not in step["do"] else ["*"]
    td = step.get("template_does")
    inner = []
    title_html = f'<span class="qst">{et(_title(step))}</span>'
    if step["id"] == "before":   # the files have one home: the zip, unpacked once
        inner.append(f"<div{ctx.when({'method': [x for x in ctx.mod['methods'] if x != 'template-portal']})}>{files_home()}</div>")
    if step["id"] == "abstract-settings":
        ms = [x for x in ms if x != "template-portal"]
        form = {"method": ["template-portal"]}
        dest = ctx.steps["abstract-destination"]["template_does"]["applies_when"]
        title_html = (f"<span class=\"qst\"{ctx.when({'not': form})}>{et(_title(step))}</span>"
                      f'<span class="qst"{ctx.when(form)}>Collect the six destination values</span>')
        inner.append(f"<div{ctx.when({'all': [form, {'not': dest}]})}>{six_values(ctx)}</div>")
        inner.append(f"<div{ctx.when({'all': [form, dest]})}><p class=\"tdo\"><b>The template passes these values to Abstract.</b></p>"
                     "<p>With the destinations created by the template, there is nothing to collect: the deployment reads the six values itself.</p>"
                     + done("The output <code>abstractDestinations</code> lists the destination.") + "</div>")
    if step["id"] == "template-parameters":
        inner.append(params_help(ctx))
    groups: dict[str, list[str]] = {}
    for x in ms:
        h = variant(ctx, step, x)
        if h is None:
            fb = FALLBACK.get(x)
            h2 = variant(ctx, step, fb) if fb and fb in step["do"] else None
            if h2 is None:
                portal = {"template-powershell": "template-portal", "manual-powershell": "manual-portal"}.get(x)
                h2 = variant(ctx, step, portal) if portal and portal in step["do"] else None
                h = ('<p class="qalt">This step is done in the portal.</p>' + h2) if h2 else '<p class="qalt">Follow the full steps in the chapter.</p>'
            else:
                h = '<p class="qalt">This step uses the Azure CLI.</p>' + h2
        groups.setdefault(h, []).append(x)
    for h, xs in groups.items():
        cond = True if xs == ["*"] else {"method": xs}
        if step["id"] == "template-parameters":
            continue
        if td:
            cond = {"all": [cond, {"not": td["applies_when"]}]} if cond is not True else {"not": td["applies_when"]}
        inner.append(f"<div{ctx.when(cond)}>{h}</div>")
    if td:
        inner.append(f"<div{ctx.when(td['applies_when'])}><p class=\"tdo\"><b>{et(td['title'])}.</b></p>{template_does_html(ctx, step)}</div>")
    if step["id"] == "template-deploy":
        inner.append(f"<div{ctx.when({'method': ['template-portal']})}><p><a class=\"btn\" href=\"{E(step['deploy_button'])}\" target=\"_blank\" rel=\"noopener\">Deploy to Azure</a></p>"
                     '<p><b>Fields to set for your choices</b></p><div id="formset">' + form_set_html(ctx, ctx.default) + "</div></div>")
    if step["id"] == "content-hub":
        inner.append(hub_list(ctx))
    if step["id"] == "verify":
        inner.append(queries_html(ctx, quick=True))
    dl = downloads(ctx, step)
    if dl:
        inner.append(dl)
    chapter = STEP_CHAPTER[step["phase"]] if step["id"] not in ("workspace", "dce", "table", "vendor-tables", "lake-table") else "byhand"
    if step["phase"] == "Content" or (step["phase"] in ("Azure resources",) and step["id"] in ("workspace", "dce")):
        chapter = "byhand" if step["applies_when"] != True else chapter  # noqa: E712
    num = next(c[1] for c in T.CHAPTERS if c[0] == chapter)
    name = next(c[3] for c in T.CHAPTERS if c[0] == chapter)
    inner.append(f'<p class="qdeep">Full steps: <a href="#s-{E(step["id"])}" data-from="q-{E(step["id"])}">chapter {num}, {E(name)}</a></p>')
    if step.get("done_extra"):   # where the Object ID the template asks for comes from
        inner.insert(-1, f"<p class=\"qalt\"{ctx.when({'method': step['done_extra']['methods']})}>{et(step['done_extra']['text'])}</p>")
    return (f"<li class=\"qstep\" id=\"q-{E(step['id'])}\"{ctx.when(step['applies_when'], full=True)}><details><summary>{title_html}"
            f'<span class="qsw">{ch((sentences(why_text(step)) or [""])[0])}</span></summary><div class="qsb">{"".join(inner)}</div></details></li>')


def files_home() -> str:
    return ('<ol class="qacts"><li>Download <a class="dl" href="files/abstract-sentinel-files.zip" download>abstract-sentinel-files.zip</a> and unzip it. '
            f"It unpacks to one folder, <code>{FOLDER}</code>, which holds every file this guide uses.</li>"
            f"<li>Open your shell in the folder that contains <code>{FOLDER}</code>. Every command in this guide reads its files from <code>./{FOLDER}</code>.</li>"
            f"<li>By hand with a vendor table: copy the files in <code>{FOLDER}/assembled/&lt;your vendor&gt;/</code> into <code>{FOLDER}/</code>. "
            "They are the rule and content files for that vendor and replace the general ones of the same name.</li></ol>")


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
            f"<code>{FOLDER}</code>, beside <code>azuredeploy.json</code>. It holds your choices, and only the values that differ from the template's defaults.</li>"
            f"<li{ctx.when({'options.workspace': ['new']})}>With a new workspace the file names none: the template creates one and names it.</li>"
            f'<li>Replace each value in angle brackets:<ul class="qlist">{lis}</ul></li></ol>'
            + done("abstract.parameters.json holds your values in place of every placeholder."))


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
        rows.append((e["form"][-1] if e["parameter"] in ("keyVaultMode",) else e["form"][0], val))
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
        rows.append((ctx.when({"sources": [h["option"]]}), [E(h["label"]), ", ".join(E(s) for s in h["solutions"]), ", ".join(f"<code>{E(t)}</code>" for t in h["tables"]), hub_by(ctx, h)]))
    return table(["Vendor", "Content hub solution", "Table it reads", "Installed by"], rows)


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
            if re.match(r"<(code|pre|script)\b", part):
                depth += 1
            elif re.match(r"</(code|pre|script)>", part):
                depth -= 1
        elif depth == 0 and part.strip():
            for rx, to in QUICK_TERMS:
                part = re.sub(rx, to, part)
        out.append(part)
    return "".join(out)


def stage_vis(mod: dict, phases: list[str]):
    """When a quick start stage shows: when any of its steps does. The list, the hero rail and the badge all use it."""
    conds = [s["applies_when"] for s in mod["steps"] if s["phase"] in phases]
    return True if any(c is True for c in conds) else {"any": conds}


def hero_rail(ctx: Ctx) -> tuple[str, int]:
    out, n = [], 0
    for name, phases, st, _d in STAGES:
        vis = stage_vis(ctx.mod, phases)
        n += m.applies(vis, ctx.default)
        out.append(f'<a href="#q-steps" class="hstep" style="--c:{T.STAGE_COLOR[st]}"{ctx.when(vis, full=True)}><b>{n}</b><span>{E(name)}</span></a>')
    return "".join(out), n


def quick(ctx: Ctx) -> str:
    mod = ctx.mod
    P = []

    def part(pid, _kicker, title_html, body):
        n = len(P) + 1
        P.append(f'<section class="part" id="{pid}"><p class="kicker">Quick start · {n} of 9</p><h3>{title_html}</h3>{body}</section>')

    # 1 what this does
    flow = "".join((f'<span class="{c}">{E(t)}</span>' if c else f"<span>{E(t)}</span>") + ('<b aria-hidden="true"></b>' if i < len(T.FLOW) - 1 else "")
                   for i, (t, c) in enumerate(T.FLOW))
    dia = expander("The architecture", '<figure class="diagram"><button class="zoom" type="button" data-src="shots/architecture.png" aria-label="How the deployment fits together">'
                   '<img src="shots/architecture.png" alt="How the deployment fits together" loading="lazy"></button></figure>', cls="qmore2")
    part("q-what", "", 'What this <span class="bar">does</span>', f'<p class="lead">{E(T.WHAT_SHORT)}</p><div class="qflow">{flow}</div>{dia}')
    # 2 what you need
    need = table(["Party", "What it needs", "Who provides it"], [[f"<b>{E(a)}</b>", E(b), E(c)] for a, b, c in T.NEED])
    roles = expander("Every role and permission", table(["Role", "On", "Who holds it, and why"], [[f"<b>{E(a)}</b>", E(b), E(c)] for a, b, c in T.ROLES]), cls="qmore2")
    part("q-need", "", 'What you <span class="bar">need</span>', need + roles)
    # 3 what changes
    tiles = "".join(f'<div><span class="big">{E(n)}</span><span>{E(t)}</span></div>' for n, t in T.COUNTS)
    cols = ('<div class="qcols"><div class="qcol add"><p class="vh">Added</p><ul>' + "".join(f"<li>{E(x)}</li>" for x in T.ADDED) + "</ul></div>"
            '<div class="qcol keep"><p class="vh">Stays exactly as it is</p><ul>' + "".join(f"<li>{E(x)}</li>" for x in T.KEPT) + "</ul></div></div>")
    part("q-changes", "What changes", 'What <span class="bar">changes</span>', f'<div class="facts big6">{tiles}</div>{cols}')
    # 4 how to deploy
    rows = [[f"<b>{E(w[1])}</b>" + (' <span class="rectag">Recommended</span>' if w[0] == "template-portal" else ""), E(w[2]), E(w[3]), E(w[4])] for w in T.WAYS]
    part("q-deploy", "", 'How to <span class="bar">deploy</span>',
         note(f"<b>Recommended.</b> {E(T.RECOMMEND)}", "info") + table(["Way", "Best for", "What you need", "How to undo"], rows))
    # 5 the steps
    stages = []
    shown_n = 0
    for name, phases, stage, stage_done in STAGES:
        ss = [s for s in mod["steps"] if s["phase"] in phases]
        vis = stage_vis(mod, phases)
        shown_n += m.applies(vis, ctx.default)
        i = shown_n
        last_done = done(cap(E(stage_done)))
        stages.append(f"<li class=\"qs\" style=\"--c:{T.STAGE_COLOR[stage]}\"{ctx.when(vis, full=True)}><details><summary><span class=\"qn\">{i}</span><span class=\"qb\">"
                      f'<span class="qt">{E(name)}</span><span class="qw"><b>{E(T.STAGE_NAME[stage])}</b><span class="qcnt" data-count></span></span></span><span class="qx"></span></summary>'
                      f'<div class="qbody"><ol class="qsub">{"".join(quick_step(ctx, s) for s in ss)}</ol>{last_done}</div></details></li>')
    tools = '<div class="qtools"><button type="button" class="linkbtn" id="qopen">Open every step</button></div>'
    part("q-steps", "", 'The <span class="bar">steps</span>',
         chooser(ctx) + tools + f'<ol class="qsteps">{"".join(stages)}</ol>'
         + f'<p class="qdeep scn">{E(T.SCENARIO_LINE)} {link("arm", "arm-scenarios", "Scenarios, in chapter 01")}</p>'
         + f'<p class="qalt"><b>How many destinations.</b> {E(T.DEST_RULE)} {link("connect", "connect-count", "How many destinations, in chapter 05")}</p>')
    # 6 routes
    cat = {c["option"]: c for c in mod["assembly"]["catalog"]}
    lanes_by_opt: dict[str, list[dict]] = {}
    for c in mod["assembly"]["catalog"]:
        lanes_by_opt.setdefault(c["option"], []).append(c)
    del cat
    routes = []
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
    part("q-routes", "", '<span class="bar">Routes</span>',
         '<p class="lead">One expander for each vendor you picked: where to route it in Abstract, the filter each route applies on the rule, and the table it feeds. '
         'A family rule is a second Data Collection Rule that holds one group of vendors, named <code>abstract-dcr-&lt;family&gt;</code>; it has its own destination in Abstract.</p>'
         + "".join(routes) + f'<p class="qdeep">Every vendor: {link("sources", "sources", "chapter 02, Sources and tables")}</p>')
    # 7 Microsoft's documentation
    drows = []
    for h in mod["content_hub"]:
        if not h or not h.get("solutions"):
            continue
        drows.append((ctx.when({"sources": [h["option"]]}),
                      [f"<b>{E(h['label'])}</b>", E(", ".join(h["solutions"])) + " with its own data connector",
                       "Abstract fills " + ", ".join(f"<code>{E(t)}</code>" for t in h["tables"]) + ". Install the solution for its content; leave its connector disconnected."]))
    pages = '<div class="docs"><p class="vh">Microsoft\'s key pages</p><ul>' + "".join(f'<li><a href="{E(u)}" target="_blank" rel="noopener">{E(t)}</a></li>' for t, u in T.MS_PAGES) + "</ul></div>"
    part("q-docs", "", 'Microsoft\'s documentation, and <span class="bar">how this differs</span>',
         note(f"<b>The rule.</b> {E(T.ONE_PATH)}", "warn") + table(["Vendor", "Microsoft's own path", "This guide"], drows) + pages)
    # 8 check and keep current
    part("q-check", "Check and keep current", 'Check and <span class="bar">keep current</span>',
         '<p class="lead">After go-live, run the checks of the Verify step: the error query, and one query for each table you chose. Afterwards the health rules watch the feed.</p>'
         + '<ul class="qlist">' + "".join(f"<li>{E(x)}</li>" for x in T.KEEP_CURRENT) + "</ul>"
         + f'<p class="qdeep">The queries: {link("verify", "verify-queries", "chapter 06, Verify")}</p>')
    # 9 done when
    part("q-done", "Done when", '<span class="bar">Done</span> when', '<ul class="donelist">' + "".join(f"<li>{E(x)}</li>" for x in T.DONE_WHEN) + "</ul>")
    return "".join(P)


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

        def walk(items):
            for e in items:
                t = e["type"].split(".")[-1]
                if t == "Section":
                    walk(e.get("elements", []))
                    continue
                if t not in _FIELD_TYPES or e["name"].endswith("Block"):   # a ...Block box only carries a validation message
                    continue
                tt = e.get("toolTip")
                if isinstance(tt, dict):
                    tt = tt.get("password") or next(iter(tt.values()), "")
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
                    deps = [labels[n] for n in names if n not in ("depth", "choice", "partDataPlane", "partContent", "partDiscovery", e["name"]) and labels.get(n)]
                    if any(n in ("choice", "partDataPlane", "partContent", "partDiscovery") for n in names):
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
        out.append({"tab": tab, "fields": fields})
    return out


# The Abstract app, Vendor tables and Playbooks tabs gained fields; their pictures are shown once captured into shots/.
FORM_SHOTS = {"Basics": ["sentinel-arm/shots/form-basics.webp"], "Abstract app": ["sentinel-walkthrough-src/form-app-script.webp"],
              "Data collection": ["sentinel-arm/shots/form-collection.webp"], "Vendor tables": ["sentinel-walkthrough-src/form-vendors-hub.webp"],
              "Playbooks": ["sentinel-walkthrough-src/form-playbooks-destination.webp"]}
FORM_CAPTIONS = {"form-basics.webp": "The form's Basics tab: what to set up, how much to show, and the workspace.",
                 "form-collection.webp": "The Data collection tab with Store each event once ticked.",
                 "form-app-script.webp": "The Abstract app tab with Create it with a deployment script chosen.",
                 "form-vendors-hub.webp": "The Vendor tables tab with a vendor selected and its Content hub solution ticked for install.",
                 "form-playbooks-destination.webp": "The Playbooks tab with the API key stored and the Abstract destinations ticked."}
SHOT_SRC = HERE / "shots"   # captured for this guide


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
    "abstract-sentinel-app": "Registers the Abstract app, only when the template is set to: the script, its Key Vault and the script identity's role on it.",
    "abstract-sentinel-data-plane": "The workspace side Abstract sends to: endpoint, rule, tables, error log and the role for the Abstract app.",
    "abstract-sentinel-dcr-<family>": "One Data Collection Rule for each family you move to its own rule.",
    "abstract-sentinel-content": "The Sentinel content package and every item in it, each behind its own switch.",
    "abstract-sentinel-playbook-grants": "The playbooks' roles on the API key secret and the workspace.",
    "abstract-sentinel-discovery": "A read-only inventory of the workspace, written to a storage account.",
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
        text = text or "Part of this module."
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


def ch_arm(ctx: Ctx) -> list[tuple[str, str, str, str]]:
    mod, S = ctx.mod, ctx.steps
    parts = []
    # before
    pre = (table(["Role", "On", "Who holds it, and why"], [[f"<b>{E(a)}</b>", E(b), E(c)] for a, b, c in T.ROLES])
           + '<ul class="qlist"><li>An existing workspace must be in the resource group you deploy to and already run Microsoft Sentinel.</li>'
             "<li>Deploy in Incremental mode only. Complete mode deletes everything else in the resource group.</li>"
             "<li>The three template extras run as deployment scripts: the subscription needs the Microsoft.ContainerInstance and Microsoft.Storage providers registered, "
             "and an Azure Policy that denies storage accounts with shared-key access or container instances blocks them.</li></ul>"
           + step_card(ctx, S["before"], m.TEMPLATED) + step_card(ctx, S["app"], m.TEMPLATED))
    parts.append(("arm-before", "Before you deploy", "Roles, the resource group and the Abstract app.", pre))
    # the form
    ui = json.loads((OUT / "files/createUiDefinition.json").read_text())
    tabs = form_tabs(ui)
    fh = [f'<p><a class="btn" href="{E(S["template-deploy"]["deploy_button"])}" target="_blank" rel="noopener">Deploy to Azure</a></p>'
          '<p>The button opens the form in the Azure portal. Each tab below lists every field in the order the form shows it. '
          "Recommended settings shows the fields a first install needs; Show every setting, on Basics, shows the rest.</p>"]
    for t in tabs:
        rows = []
        for f in t["fields"]:
            ctx.fields += 1
            opts = f'<br><span class="muted small">Choices: {E(", ".join(f["options"][:8]))}{" and more" if len(f["options"]) > 8 else ""}</span>' if f["options"] and f["type"] in ("OptionsGroup",) else ""
            when = f["when"][:1].upper() + f["when"][1:]
            rows.append([f"<b>{et(f['label'])}</b>" + (f'<br><span class="muted small">{et(f["shown"])}</span>' if f["shown"] else ""),
                         et(f["what"]) + opts + (f'<br><b>When to change it</b> {et(when)}' if when else "")
                         + (f'<br><span class="muted small">Where to look: {et(f["find"])}</span>' if f["find"] else ""),
                         f"<code>{et(f['default'])}</code>", et(f["consequence"])])
        fh.append(expander(f"<span>{E(t['tab'])}</span>", form_shot(ctx, t["tab"]) + table(["Field", "What it does", "Default", "Consequence"], rows, cls="stack fields"),
                           meta=f"{len(t['fields'])} fields", eid=f"form-{re.sub(r'[^a-z]+', '-', t['tab'].lower())}"))
    fh.append(expander("<span>Review + create</span>", '<ol class="qacts"><li>Wait for validation to pass and read the summary.</li><li>Select <b>Create</b>.</li>'
                       "<li>Keep the deployment name shown at the top: the outputs are read from it.</li></ol>"
                       + "".join(fig(ctx, s) for s in S["template-outputs"].get("screenshots") or []), meta="Last tab"))
    parts.append(("arm-form", "The Deploy to Azure form, tab by tab", "Every field: its label, what it does, its default and when to change it.", "".join(fh)))
    # the same by command
    cmd = ('<p class="lead2">The same template from a shell. Where a step has no PowerShell tab, use its Azure CLI tab: both deploy the same file.</p>'
           + "".join(step_card(ctx, S[sid], m.FILE_METHODS, str(i)) for i, sid in enumerate(["get-template", "template-parameters", "template-preview", "template-deploy"], 1))
           + '<div class="pbox"><p><b>Your parameters file</b></p><p class="muted">Built from the choices at the top of the quick start. Replace each value in angle brackets.</p>'
             f'<div id="paramsview">{code(json.dumps(m.params_file(ctx.default), indent=2), "JSON")}</div>'
             '<p><button class="btn" type="button" data-build="parameters">Download abstract.parameters.json</button></p></div>')
    parts.append(("arm-commands", "The same deployment by Azure CLI, PowerShell and Bicep", "Get the template, write the parameters file, preview, deploy.", cmd))
    # the three opt-ins
    opt = "".join(expander(f"<span>{et(S[sid]['template_does']['title'])}</span>", template_does_html(ctx, S[sid]), eid=f"optin-{sid}",
                           meta=E(S[sid]["template_does"]["main"]))
                  for sid in ("app", "content-hub", "abstract-destination"))
    parts.append(("arm-optins", "Three things the template can do for you", "Register the app, install the Content hub solutions, create the Abstract destinations. Each is off until you choose it.",
                  note(E(T.OPTINS_NOTE), "info") + opt))
    # what it creates
    tpl = json.loads((OUT / "files/azuredeploy.json").read_text())
    cr = "".join(expander(f"<span>{E(g)}</span>", (f"<p>{E(MODULES[g])}</p>" if MODULES.get(g) else "") + table(["Resource", "Type", "What it is for", "Depends on"], rows, cls="stack wrapcode"),
                          meta=f"{len(rows)} resources") for g, rows in resource_groups(tpl).items())
    parts.append(("arm-creates", "What the template creates, resource by resource", "Each group is one part of the deployment; the last column names the settings that switch a resource on.", cr))
    # outputs
    use = dict(arm.OUTPUT_USE)
    use.update(T.OUTPUT_EXTRA)
    orow = [[f"<code>{E(o)}</code>", et(safe_text(use.get(o, "")))] for o in tpl["outputs"]]
    parts.append(("arm-outputs", "Outputs", "What the deployment hands back, and where each value goes.",
                  table(["Output", "What it is for"], orow) + step_card(ctx, S["template-outputs"], m.TEMPLATED)))
    names = sorted(json.loads((OUT / "files/azuredeploy.json").read_text())["parameters"], key=len, reverse=True)
    pcode = lambda x: re.sub(r"(?<![\w<>-])(" + "|".join(names) + r"|abstract-dcr-&lt;family&gt;|abstract-dcr|abstract-dce|AbstractEventLogs_CL|deploy\.sh)(?![\w-])", r"<code>\1</code>", x)  # noqa: E731
    sc = "".join(expander(f"<span>{E(t)}</span>", f"<p><b>{et(short)}</b></p>" + '<ul class="qlist">' + "".join(f"<li>{pcode(et(x))}</li>" for x in pts) + "</ul>", eid=f"sc-{sid}")
                 for sid, t, short, pts in T.SCENARIOS)
    parts.append(("arm-scenarios", "Scenarios: what happens to what you already have", "Open the case that matches yours.", sc))
    parts.append(("arm-first", "On a new workspace: deploy, then redeploy once", "Microsoft Sentinel creates its own tables shortly after it is switched on.", note(E(T.FIRST_DEPLOY), "info")))
    return parts


# ---------------------------------------------------------------------------------------------------------------------
# Chapters 2 to 8
# ---------------------------------------------------------------------------------------------------------------------
def ch_sources(ctx: Ctx):
    mod = ctx.mod
    hub = {h["option"]: h for h in mod["content_hub"] if h}
    rows = []
    for c in mod["questions"][1]["choices"]:
        h = hub.get(c["value"])
        sol = ", ".join(h["solutions"]) if h and h.get("solutions") else ("None needed" if c["value"] == m.CATCH_ALL else "Microsoft's built-in ASIM parsers")
        fam = c["family"] + (" (own rule only)" if c["family_only"] else "")
        rows.append([f"<b>{E(c['label'])}</b><br><code>{E(c['value'])}</code>", "<br>".join(f"<code>{E(t)}</code>" for t in c["tables"]), E(fam), E(sol),
                     "On" if c["store_raw_events"] else "Not needed"])
    p1 = table(["Vendor option", "Table it fills", "Lane family", "Content hub solution", "Store Raw Events"], rows, cls="stack wrapcode")
    det = []
    for c in mod["questions"][1]["choices"]:
        if c["value"] == m.CATCH_ALL:
            continue
        h = hub.get(c["value"]) or {}
        gives = "".join(f"<li>{et(g['source'])}: {et(g['gives'])}</li>" for g in h.get("gives") or [])
        body = (f"<p>{et(safe_text(c['detail']))}</p>" + (f"<p>{E(T.RAW_NOT_NEEDED[c['value']])}</p>" if c["value"] in m.RAW_NOT_NEEDED else "")
                + (f"<p><b>What the Microsoft solution gives you</b></p><ul class=\"qlist\">{gives}</ul>" if gives else "")
                + (f"<p>New table created when missing: {', '.join(f'<code>{E(t)}</code>' for t in c['new_tables'])}.</p>" if c["new_tables"] else "")
                + f"<p>Lanes: {', '.join(f'<code>{E(x)}</code>' for x in c['lanes'])}.</p>")
        det.append(expander(f"<span>{E(c['label'])}</span>", body, meta=E(c["tables"][0]), eid=f"src-{c['value']}"))
    S = ctx.steps
    p3 = (note(f"<b>The rule.</b> {E(T.ONE_PATH)}", "warn") + step_card(ctx, S["content-hub"], m.TEMPLATED + m.MANUAL) + hub_list_static(ctx))
    return [("sources-all", "Every vendor option", "Pick a vendor and Abstract fills the table Microsoft's content for it reads. Check Point is the worked example throughout: it arrives as CEF, in CommonSecurityLog.", p1),
            ("sources-detail", "Vendor by vendor", "What each option writes and what reads it.", "".join(det)),
            ("sources-hub", "Content hub solutions", "Install the solution; leave its connector disconnected.", p3)]


def hub_list_static(ctx: Ctx) -> str:
    rows = [[E(h["label"]), ", ".join(E(s) for s in h["solutions"]), ", ".join(f"<code>{E(t)}</code>" for t in h["tables"]), hub_by(ctx, h)]
            for h in ctx.mod["content_hub"] if h and h.get("solutions")]
    return table(["Vendor", "Content hub solution", "Table it reads", "Installed by"], rows)


def _how(text: str) -> str:
    t = clean(text)
    t = re.sub(r"^step ([a-z-]+):?", lambda mt: "By hand, in the step for this component:", t)
    return safe_text(t)


def ch_ingestion(ctx: Ctx):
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
    return parts


def ch_content(ctx: Ctx):
    mod, S = ctx.mod, ctx.steps
    q = {x["id"]: x for x in mod["questions"]}
    rows = [[f"<b>{et(c['label'])}</b>", et(safe_text(c.get("detail") or c["what"]))] for c in q["content"]["choices"]]
    p1 = table(["Item", "What it is"], rows) + "<p>With the template, each item is a switch on the Content tab and is on by default. The analytics rules install switched off: turn on the ones you want.</p>"
    conn = "".join(expander(f"<span>{et(sentences(c['what'])[0])}</span>", f"<p>{et(safe_text(c['what']))}</p><p>{et(safe_text(c.get('stated', '')))}</p>") for c in mod["connectors"])
    pb = (f"<p>{et(safe_text(q['playbooks']['detail']))}</p><p>{et(safe_text(q['keyVaultMode']['detail']))}</p>"
          + note("One Abstract API key serves the playbooks, the destinations the template creates, and later automation. It is stored once, in Key Vault, and its address is the output "
                 "<code>abstractApiKeySecretUri</code>.", "info"))
    hand = "".join(step_card(ctx, s, m.MANUAL) for s in mod["steps"] if s["phase"] == "Content")
    return [("content-items", "What is installed", "The package Abstract Security for Microsoft Sentinel, item by item.", p1),
            ("content-connectors", "The connector tile and Microsoft's connectors", "The tile shows status; it collects nothing.", conn),
            ("content-playbooks", "Playbooks and the shared API key", "Three playbooks, one key.", pb + step_card(ctx, S["keyvault"], m.TEMPLATED + m.MANUAL)),
            ("content-hand", "Each item by hand", "The same content, created one item at a time.", hand)]


def ch_connect(ctx: Ctx):
    mod, S = ctx.mod, ctx.steps
    a = mod["abstract_side"]
    rows = [[f"<b>{et(f['label'])}</b>", et(f["step"]), et(f["where_in_azure"])] for f in a["fields"]]
    p1 = (f"<p>In Abstract: {et(a['console_path'])}.</p>" + table(["Field in Abstract", "Section", "Where the value is in Azure"], rows)
          + step_card(ctx, S["abstract-settings"], m.TEMPLATED + m.MANUAL))
    ways = (expander("<span>The template creates it</span>", template_does_html(ctx, S["abstract-destination"]), meta="Template")
            + expander("<span>A script creates it</span>", "<p>After a template deployment, <code>connect-abstract.sh</code> creates or updates the main rule's destination through the Abstract API from the deployment's outputs. "
                       "The output <code>abstractCommands</code> holds the command for your deployment.</p>" + downloads(ctx, S["abstract-destination"], None), meta="Script")
            + expander("<span>By hand in Abstract</span>", variant(ctx, S["abstract-destination"], "*") or "", meta="Abstract console"))
    p3 = step_detail(ctx, S["abstract-route"], m.TEMPLATED + m.MANUAL)
    raw = [c["label"] for c in mod["questions"][1]["choices"] if c.get("store_raw_events")]
    p3 += "<p><b>Sources that need Store Raw Events On</b></p><p>" + ", ".join(E(x) for x in raw) + ".</p>"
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
    return [("connect-count", "How many destinations, and how to name them", "One for each rule.", count),
            ("connect-settings", "The settings file", "Six values, with where each one is in the portal.", p1),
            ("connect-destination", "The destination, three ways", et(safe_text(S["abstract-destination"]["why"])), ways),
            ("connect-routes", "Routes", "Connect each source to the destination of the rule it belongs on.", p3)]


def ch_verify(ctx: Ctx):
    S = ctx.steps
    v = S["verify"]
    figs = "".join(fig(ctx, s) for s in v.get("screenshots") or [])
    p1 = f'<p class="lead2">{why_html(v)}</p>' + (variant(ctx, v, "*") or "") + (expander("Screenshots", f'<div class="figs">{figs}</div>', cls="qmore2") if figs else "")
    return [("verify-run", "Run the checks", "In Microsoft Sentinel, Logs.", p1),
            ("verify-queries", "The queries", "One for each table group. The first shows rows Azure refused; it should return none.", queries_html(ctx).replace(" hidden", "").replace("data-when", "data-w0"))]


def ch_byhand(ctx: Ctx):
    mod = ctx.mod
    parts = []
    intro = ('<p class="lead2">Each step opens to three tabs: the Azure portal, the Azure CLI and Azure PowerShell. Where a step has no PowerShell tab, use its Azure CLI tab. '
             "Run the settings block of Before you start once in each shell session; later blocks read its values.</p>")
    for phase in mod["phases"]:
        ss = [s for s in mod["steps"] if s["phase"] == phase and any(x in s["do"] for x in m.MANUAL + ["*"])
              and m.applies(cond_split(mod, s["applies_when"])[0], dict(ctx.default, method="manual-cli", sources=[c["value"] for c in mod["questions"][1]["choices"]]))]
        if not ss or phase == "Content":
            continue
        body = "".join(step_card(ctx, s, m.MANUAL) for s in ss)
        parts.append((f"hand-{re.sub(r'[^a-z]+', '-', phase.lower())}", phase, "", (intro if not parts else "") + body))
    parts.append(("hand-content", "Content", "", f'<p>Each content item by hand is in {link("content", "content-hand", "chapter 04, Content")}.</p>'))
    return parts


def ch_reference(ctx: Ctx):
    mod = ctx.mod
    title = {s["id"]: _title(s) for s in mod["steps"]}
    cats: dict[str, list] = {}
    nfiles = 0
    for fid, meta in mod["files"].items():
        nfiles += 1
        used = ", ".join(f'<a href="#s-{E(s)}">{et(title[s])}</a>' for s in meta["used_by"]) or "Reference"
        where = et(meta["where"]["portal"]) if isinstance(meta.get("where"), dict) and not re.search(r"Not used|az |New-Az", meta["where"]["portal"]) else "With the Azure CLI or PowerShell tab of its step"
        if meta.get("assembled"):
            name = f"<b>{E(fid)}</b><br><span class=\"muted small\">Built for your choices in the step that uses it</span>"
        else:
            name = f'<a class="dl" href="files/{E(fid)}" download>{E(fid)}</a><br><span class="muted small">{meta["bytes"]:,} bytes</span>'
        cats.setdefault(meta["category"], []).append([name, et(safe_text(meta["what"])), where, used])
    catname = lambda c: c.replace("-", " ").capitalize()  # noqa: E731
    files = ('<p><a class="btn" href="files/abstract-sentinel-files.zip" download>Download every file as one zip</a></p>'
             + "".join(expander(f"<span>{E(catname(c))}</span>", table(["File", "What it is", "Where it goes", "Step"], rows, cls="stack wrapcode"), meta=f"{len(rows)} files")
                       for c, rows in sorted(cats.items())))
    settings = settings_ref.settings("azure-destination-sentinel-solution")
    groups: dict[str, list] = {}
    for s in settings:
        tab = s.form[0].split(" › ")[0] if s.form else "Parameters file only"
        d = safe_text(s.description)
        groups.setdefault(tab, []).append([f"<code>{E(s.name)}</code><br><span class=\"muted small\">{E(s.type)}</span>",
                                           "<br>".join(et(f) for f in s.form) or "Not on the form", f"<code>{E(s.default if s.default != '' else 'empty')}</code>", et(d)])
    sett = "".join(expander(f"<span>{E(g)}</span>", table(["Parameter", "On the form", "Default", "What it does"], rows, cls="stack wrapcode"), meta=f"{len(rows)} settings")
                   for g, rows in groups.items())
    ctx.nfiles, ctx.nsettings = nfiles, len(settings)
    return [("ref-files", "Every file", "What each file is, where it goes and the step that uses it.", files),
            ("ref-settings", "Every setting", "Each parameter of the template, grouped by the form tab that sets it.", sett)]


CHAPTER_FN = {"arm": ch_arm, "sources": ch_sources, "ingestion": ch_ingestion, "content": ch_content, "connect": ch_connect,
              "verify": ch_verify, "byhand": ch_byhand, "reference": ch_reference}


# ---------------------------------------------------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------------------------------------------------
def title_html(words) -> str:
    return " ".join(f'<span class="bar">{E(t)}</span>' if hi else E(t) for t, hi in words)


def chapters(ctx: Ctx) -> list[dict]:
    out = []
    for cid, num, stage, tab, words, lede in T.CHAPTERS:
        out.append({"id": cid, "num": num, "stage": stage, "tab": tab, "words": words, "lede": lede, "parts": CHAPTER_FN[cid](ctx)})
    return out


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
    return faces + css.replace('--mono:"JetBrains Mono",', '--mono:"JetBrains Mono NL",')


def render(ctx: Ctx) -> str:
    q = quick_terms(quick(ctx))
    chs = chapters(ctx)
    tabs = "".join(f'<a href="#{c["id"]}" data-tab="{c["id"]}" style="--c:{T.STAGE_COLOR[c["stage"]]}"><b>{c["num"]}</b>{E(c["tab"])}</a>' for c in chs)
    jump = "".join(f'<li><a class="jm" href="#{c["id"]}"><b>{c["num"]}</b>{E(c["tab"])}</a><ul>' + "".join(f'<li><a href="#{p[0]}">{E(p[1])}</a></li>' for p in c["parts"]) + "</ul></li>" for c in chs)
    views = []
    for i, c in enumerate(chs):
        toc = "".join(f'<li><a href="#{p[0]}">{E(p[1])}</a></li>' for p in c["parts"])
        body = "".join(f'<section class="part" id="{p[0]}"><p class="kicker">{c["num"]} · {E(T.STAGE_NAME[c["stage"]])}</p><h3>{E(p[1])}</h3>'
                       + (f'<p class="lead">{p[2]}</p>' if p[2] else "") + p[3] + "</section>" for p in c["parts"])
        prev = chs[i - 1] if i else None
        nxt = chs[i + 1] if i + 1 < len(chs) else None
        pnav = ('<nav class="pnav" aria-label="Chapters">'
                + (f'<a href="#{prev["id"]}"><small>Previous</small>{E(prev["tab"])}</a>' if prev else '<a href="#quick"><small>Previous</small>Quick start</a>')
                + '<a class="pq" href="#quick">Quick start</a>'
                + (f'<a class="nx" href="#{nxt["id"]}"><small>Next</small>{E(nxt["tab"])}</a>' if nxt else '<a class="nx" href="#quick"><small>Back to</small>Quick start</a>') + "</nav>")
        views.append(f'<section class="view" data-view="{c["id"]}" id="{c["id"]}" style="--c:{T.STAGE_COLOR[c["stage"]]}" hidden>'
                     f'<div class="hero"><div class="wrap herogrid"><div><p class="eyebrow">Chapter {c["num"]} · {E(T.STAGE_NAME[c["stage"]])}</p><h2>{title_html(c["words"])}</h2>'
                     f'<p class="lede">{E(c["lede"])}</p></div><div class="stagenum"><b>{c["num"]}</b><span>{E(T.STAGE_NAME[c["stage"]])}</span></div></div></div>'
                     f'<div class="wrap layout"><nav class="toc" aria-label="In this chapter"><p>In this chapter</p><ol>{toc}</ol></nav><div class="main">{body}{pnav}</div></div></section>')
    rail, nstages = hero_rail(ctx)
    quick_view = ('<section class="view" data-view="quick" id="view-quick"><div class="hero start"><div class="wrap herogrid"><div>'
                  '<p class="eyebrow">Quick start · Microsoft Sentinel</p>'
                  '<h2>Abstract Security for <span class="bar">Microsoft Sentinel</span></h2>'
                  f'<p class="lede">{E(T.WHAT)}</p><div class="heroact"><a class="btn" href="#q-steps">Start the steps <i id="stagecount">{nstages}</i></a>'
                  '<a class="btn ghost" href="#arm">Full playbook</a><a class="btn ghost" href="abstract-sentinel-playbook.pdf">PDF edition</a></div></div>'
                  f'<div class="heroart"><div class="hrail">{rail}</div></div></div></div>'
                  f'<div class="wrap layout qlayout"><div class="main">{q}</div></div></section>')
    data = {"param_map": ctx.mod["param_map"], "default": ctx.default, "labels": {c["value"]: c["label"] for qq in ctx.mod["questions"] for c in qq.get("choices", [])},
            "views": ["quick"] + [c["id"] for c in chs], "identity": m.APP_IDENTITY, "vendor": m.VENDOR_ACCOUNT, "client": m.APP_CLIENT, "app": arm.APP,
            "sep": m._SEP, "folder": FOLDER}
    css = kit_css() + (HERE / "page.css").read_text()
    js = (HERE / "applies.js").read_text() + (HERE / "page.js").read_text()
    head = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{E(T.TITLE)}: setup playbook</title>"
            '<meta name="description" content="Set up Abstract Security for Microsoft Sentinel: quick start, the ARM template field by field, every vendor, and every file.">'
            '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            f'<link rel="stylesheet" href="{FONTS}"><style>{css}</style></head>')
    top = ('<body class="quickmode"><div class="ann">Setup playbook · <b>ARM template first</b> · <a href="#q-steps">Go to the steps</a></div>'
           f'<header class="top"><div class="wrap topin"><a class="brand" href="#quick" aria-label="Quick start">{_logo("white")}</a>'
           '<span class="for">Microsoft Sentinel</span><div class="topact">'
           '<a class="btn ghost modebtn tofull" href="#arm">Full playbook</a><a class="btn ghost modebtn toquick" href="#quick">Quick start</a>'
           f'<details class="jump"><summary class="btn">Chapters</summary><nav class="jumpnav" aria-label="Chapters"><ol><li><a class="jm" href="#quick"><b>00</b>Quick start</a></li>{jump}</ol></nav></details>'
           f'</div></div><nav class="wrap tabs-main" aria-label="Chapters">{tabs}</nav></header><main>')
    foot = ('</main><a class="backpill" id="backpill" href="#q-steps" hidden>Back to the quick start</a>'
            '<dialog id="lightbox"><button class="close" type="button">Close</button><img alt=""></dialog>'
            '<footer class="foot"><div class="wrap">Abstract Security · Abstract Security for Microsoft Sentinel · setup playbook</div></footer>'
            f'<script type="application/json" id="wt-data">{json.dumps(data, separators=(",", ":")).replace("</", "<\\/")}</script><script>{js}</script></body></html>')
    return head + top + quick_view + "".join(views) + foot


def visible_text(page: str) -> str:
    t = re.sub(r"<(script|style|pre|code)\b.*?</\1>", " ", page, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return html.unescape(t)


def gate(page: str) -> list[str]:
    hits = []
    for mt in BANNED.finditer(visible_text(page)):
        s = visible_text(page)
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


def build(out: Path = OUT, strict: bool = True) -> dict:
    mod = model()
    ctx = Ctx(mod)
    page = render(ctx)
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
    for f in [*MONO_FILES.values(), "OFL-JetBrainsMono.txt"]:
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
    stats = {"chapters": len(T.CHAPTERS), "steps": len(mod["steps"]), "files": len(mod["files"]), "fields": ctx.fields,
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
