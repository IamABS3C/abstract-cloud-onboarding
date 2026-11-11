"""Start: the story, four measured facts, the usual way against the Abstract way, the four-stage path and the architecture."""
from __future__ import annotations

from html import escape as e

from ..shell import Edition, View
from . import HERE, Ctx, data_uri
from ._html import TAB_COLOUR

STORY_HTML = 'Others ship data.<br>We make Sentinel<br><span class="bar">work.</span>'
LEDE = ("Every source lands where Microsoft's own content expects it. You see what each choice gives and costs before you make it, "
        "deploy it once, and prove nothing was lost.")

# (proof.json fact key, colour, caption). The number shown is the fact's value, nothing else.
FACTS = [
    ("dataflows", "var(--amber)", "dataflows on one Data Collection Rule in Abstract's lab, inside Azure's limit of 20"),
    ("asim_tables", "var(--pink)", "ASIM tables routed by that same rule, each read by Microsoft's own parsers and rules"),
    ("dcr_log_errors", "var(--teal)", "rows in DCRLogErrors after the lab run: nothing Azure refused"),
    ("real_findings_landed", "var(--blue)", "real Abstract findings sent, every one landed in ASimAlertEventLogs"),
]

# Each cell is a documented fact from compare.json, linked to its row on the How others do it tab.
USUAL = [
    ("Which table", "Cribl: one destination per table", "cribl-blog-four-tables"),
    ("Azure setup", "Edge Delta: 41 numbered portal steps", "edgedelta-setup-steps"),
    ("The IDs", "DataBahn: 8 values copied into its destination", "databahn-setup-values"),
    ("Dropped data", "Bindplane ASIM mode: records with no mapping are dropped", "bindplane-asim-drops"),
    ("Microsoft content", "Tenzir: OCSF records not mapped to ASIM automatically", "tenzir-no-asim"),
]
ABSTRACT = [
    ("Which table", "A recommendation per source, with what it lights up and what it costs"),
    ("Azure setup", "One deployment, every step with the role that does it"),
    ("The IDs", "One script fills them in after the deployment, or read them from Outputs (Build step 11)"),
    ("Dropped data", "One query that must return nothing"),
    ("Microsoft content", "Runs unchanged, and we say when to keep a source on Microsoft"),
]

JOURNEY = [
    ("discover", "read-only", "01", "Discover", "Run the discovery in your own subscription: tables, volumes, connectors, rules, cost, and the tables each rule reads."),
    ("plan", "your choices", "02", "Plan", "Pick where each source lands, with what it gives and costs, and the monthly estimate."),
    ("build", "one deploy", "03", "Build", "One deployment, one route per source, a real screen for every click."),
    ("prove", "evidence", "04", "Prove", "Rows per table, nothing refused, and a drift check against your plan."),
]


def _tile(x: int, y: int, colour: str, rgb: str, label: str, stacked: bool = False) -> str:
    extra = ""
    if stacked:
        extra = (f'<path d="M60 24 L120 58 L60 92 L0 58Z" fill="rgba({rgb},.10)" stroke="{colour}"/>'
                 f'<path d="M60 12 L120 46 L60 80 L0 46Z" fill="rgba({rgb},.12)" stroke="{colour}"/>')
        top = f'<path d="M60 0 L120 34 L60 68 L0 34Z" fill="rgba({rgb},.16)" stroke="{colour}"/>'
        sides = ""
    else:
        top = f'<path d="M60 0 L120 34 L60 68 L0 34Z" fill="rgba({rgb},.16)" stroke="{colour}"/>'
        sides = (f'<path d="M0 34 L0 52 L60 86 L60 68Z" fill="rgba({rgb},.30)"/>'
                 f'<path d="M120 34 L120 52 L60 86 L60 68Z" fill="rgba({rgb},.10)"/>')
    return (f'<g transform="translate({x} {y})">{extra}{top}{sides}'
            f'<text x="60" y="38" fill="#fff" font-family="JetBrains Mono" font-size="10" text-anchor="middle">{e(label)}</text></g>')


def iso_svg(asim_tables: int) -> str:
    return (
        '<svg class="iso" viewBox="0 0 560 470" role="img" aria-label="Abstract at the centre of four lanes: vendor tables, ASIM, '
        'CEF and Syslog, and the data lake">'
        '<g stroke="rgba(255,255,255,.08)" fill="none"><path d="M280 60 L540 210 L280 360 L20 210 Z"/><path d="M280 100 L470 210 L280 320 L90 210 Z"/>'
        '<path d="M150 135 L410 285"/><path d="M410 135 L150 285"/></g>'
        + _tile(110, 150, "#FF216B", "255,33,107", "VENDOR TABLES")
        + _tile(330, 150, "#f5c61e", "245,198,30", f"ASIM × {asim_tables}")
        + _tile(110, 262, "#01e69d", "1,230,157", "CEF · SYSLOG")
        + _tile(330, 262, "#2e9bf0", "46,155,240", "DATA LAKE", stacked=True)
        + '<g class="isomark" transform="translate(232 168) scale(.56)">@@MARK@@</g>'
        '<g fill="#FF216B"><rect x="226" y="112" width="8" height="8"/><rect x="240" y="122" width="6" height="6"/><rect x="214" y="126" width="5" height="5"/>'
        '<rect x="318" y="330" width="8" height="8"/><rect x="332" y="322" width="5" height="5"/></g>'
        '<g fill="#01e69d"><rect x="190" y="360" width="6" height="6"/><rect x="202" y="368" width="4" height="4"/></g></svg>'
    )


def architecture_uri() -> str:
    return data_uri(HERE / "assets/architecture-dark.webp", "image/webp")


def view(edition: Edition, ctx: Ctx) -> View:
    facts = ctx.proof["facts"]
    hero = (
        '<div class="hero"><div class="wrap"><div>'
        '<span class="eyebrow">Abstract × Microsoft Sentinel</span>'
        f'<h1 class="disp">{STORY_HTML}</h1>'
        f'<p class="lede">{e(LEDE)}</p>'
        '<div class="acts"><a class="cta" href="#discover">Start with discovery <i>→</i></a>'
        '<a class="cta ghost" href="#compare">How others do it <i>→</i></a></div></div>'
        '<div class="isowrap"><span class="script">your SOC deserves native tables</span>'
        f'{iso_svg(facts["asim_tables"]["value"])}</div></div></div>'
    )
    stats = "".join(
        f'<div class="stat" style="--c:{c}"><div class="n">{e(str(facts[k]["value"]))}</div><p>{e(cap)}</p></div>'
        for k, c, cap in FACTS
    )
    stats_sec = (f'<section class="blk" id="start-facts"><div class="wrap"><p class="kick" style="--c:var(--pink)">Measured in Abstract\'s lab</p>'
                 f'<div class="stats">{stats}</div>\n</div></section>')
    li = lambda rows: "".join(f"<li><b>{e(k)}</b><span>{e(v)}</span></li>" for k, v in rows)
    cited = "".join(f'<li><b>{e(k)}</b><span><a class="src-link" href="#cmp-{e(ref)}">{e(v)}</a></span></li>' for k, v, ref in USUAL)
    why = (
        '<section class="blk" id="start-why"><div class="wrap"><p class="kick">Why this is different</p>'
        '<h2 class="disp">Most guides hand you a destination field.<br>This one hands you <span class="bar">the reasons.</span></h2>'
        '<p class="lead">We read the public Sentinel documentation of the pipeline vendors on the '
        '<a href="#compare">How others do it</a> tab. Each documents where the data goes. This playbook adds why: what each table gives you, '
        'what it costs, who does each step, and the query that proves nothing was lost.</p>'
        f'<div class="vs"><div class="col old"><h3>The usual way</h3><ul>{cited}</ul></div>'
        f'<div class="col new"><h3>The Abstract way</h3><ul>{li(ABSTRACT)}</ul></div></div></div></section>'
    )
    cards = "".join(
        f'<a class="st" href="#{tab}" style="--c:{TAB_COLOUR[tab]}"><span class="tag">{e(tag)}</span><div class="num">{num}</div>'
        f'<h4>{e(title)}</h4><p>{e(text)}</p></a>'
        for tab, tag, num, title, text in JOURNEY
    )
    path = ('<section class="blk" id="start-path"><div class="wrap"><p class="kick" style="--c:var(--pink)">The path</p>'
            f'<h2 class="disp">Four moves. <span class="bar">No guesswork.</span></h2><div class="journey">{cards}</div></div></section>')
    scope = ('<section class="blk" id="start-scope"><div class="wrap"><p class="kick" style="--c:var(--amber)">Your scope</p>'
             '<h2 class="disp">Switch off what <span class="bar">you don\'t run.</span></h2>'
             '<p class="lead">Every family starts in scope. Switch one off and the plan, the estimate, the parameters file and the printed '
             'playbook leave it out. Your switches stay in this browser.</p>'
             '<div class="scopes" id="scope-switches"><noscript><p>The scope switches need JavaScript.</p></noscript></div></div></section>')
    arch = ('<section class="blk" id="start-arch"><div class="wrap"><p class="kick">Architecture</p>'
            '<h2 class="disp">One stream in. <span class="bar">Every table</span> Microsoft reads.</h2>'
            f'<figure class="fig dark"><img src="{architecture_uri()}" alt="Abstract sends one stream through the Logs Ingestion API to a data collection '
            'endpoint and rule in your subscription; the rule writes vendor tables, CommonSecurityLog and Syslog, the ASIM tables, the Abstract table and '
            'a lake table, each read by the matching Sentinel content"></figure>'
            '<p class="cap">Each route the rule takes and the Sentinel table it writes, as run in Abstract\'s lab.</p></div></section>')
    body = hero + stats_sec + why + path + scope + arch
    return View("start", "Start", "var(--pink)", "Abstract × Microsoft Sentinel", STORY_HTML, LEDE,
                [("start-facts", "Measured"), ("start-why", "Why it is different"), ("start-path", "The path"), ("start-scope", "Your scope"),
                 ("start-arch", "Architecture")],
                body, head=False)
