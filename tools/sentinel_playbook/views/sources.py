"""Sources: one part per proven route, in the guide's order. Each part opens with a short family header in the playbook's colours."""
from __future__ import annotations

import json
from html import escape as e
from pathlib import Path
from urllib.parse import urlparse

from .. import families as fam
from ..guide_bridge import guide_parts, without_part_title
from ..shell import Edition, View
from . import Ctx
from ._html import section, table
from .plan import FAMILY_COLOURS

MS_SOURCES = Path(__file__).resolve().parent.parent / "microsoft_sources.json"
# The catalog fields the page shows. "recommendation" is left out: it names Abstract, and this page claims nothing about Abstract
# beyond what the templates state.
MS_FIELDS = ("name", "tables", "sentinel_cost", "sentinel_cost_note", "licence_gated", "licence_to_produce", "event_hub",
             "event_hub_how", "api_pull", "api_how", "urls")
UNCONFIRMED = "Includes unconfirmed facts"

C = "var(--pink)"

# (guide part, family label, the family colour key in FAMILY_COLOURS or a colour var, toc label)
ROUTES = [
    ("okta", "Identity", "Identity", "Okta"),
    ("firewalls", "Firewalls", "Firewalls", "Firewalls and CEF"),
    ("syslog", "Network services", "Network services", "Syslog"),
    ("cloudtrail", "Cloud", "Cloud", "AWS CloudTrail"),
    ("crowdstrike", "Endpoint", "Endpoint", "CrowdStrike"),
    ("asim", "ASIM schemas", "Windows", "ASIM tables"),
    ("findings", "Abstract", "Abstract", "Abstract findings"),
    ("lake", "Data lake", "Web and proxy", "Data lake"),
]


def load_ms_sources() -> dict:
    return json.loads(MS_SOURCES.read_text(encoding="utf-8"))


def unconfirmed(row: dict) -> bool:
    """A row the catalog marks unconfirmed anywhere in the fields it carries."""
    return "unconfirmed" in json.dumps(row).lower()


def _link_text(url: str) -> str:
    u = urlparse(url)
    if u.netloc == "learn.microsoft.com":
        return [p for p in u.path.split("/") if p][-1]
    return u.netloc


def families_section() -> str:
    descs, lanes = fam.load()
    rows = []
    for f in fam.ORDER:
        for l in [x for x in lanes if x.family == f]:
            rows.append([f"<b>{e(f)}</b>", f"<code>{e(l.option)}</code>", f"<code>{e(l.table)}</code>",
                         e(l.solution) if l.solution else '<small>None: read by the Abstract content</small>'])
    fam_rows = [[f"<b>{e(f)}</b>", e(descs[f])] for f in fam.ORDER]
    inner = (
        "<p>A lane is one dataflow on the Abstract stream that writes one Microsoft table. A lane family listed in "
        "<code>laneFamilies</code> gets its own Data Collection Rule, named after the main rule (for example "
        "<code>abstract-dcr-endpoint</code>), on the same endpoint; Abstract then needs one Sentinel destination per rule, routing only "
        "that family's sources to it. The main rule is always deployed.</p>"
        + table(["Family", "What it holds"], fam_rows)
        + "<p>Each lane, the table it writes and the Content hub solution that reads that table. Install that solution from Content hub "
          "for its rules and workbooks to work on Abstract rows.</p>"
        + table(["Family", "Lane (nativeVendors)", "Table", "Content hub solution"], rows)
        + '<p class="fine">Both tables are generated from the template\'s lane files. The test workspace had these Content hub packages '
          "installed for the lane screenshots: " + ", ".join(e(n) for n in fam.LAB_HUB_PACKAGES) + ".</p>")
    return section("sources-families", "Lane families", 'Which rule writes <span class="bar">which table.</span>',
                   "Seven families, one Data Collection Rule each when you turn the family on.", inner, "var(--pink)")


def microsoft_section() -> str:
    doc = load_ms_sources()
    facts = "".join(
        f'<li><b>{e(f["topic"])}</b>{(" · " + e(f["date"])) if f["date"] else ""}. {e(f["text"])} '
        + " ".join(f'<a href="{e(u)}" target="_blank" rel="noopener">{e(_link_text(u))}</a>' for u in f["urls"]) + "</li>"
        for f in doc["facts"])
    areas: dict[str, list[dict]] = {}
    for r in doc["rows"]:
        areas.setdefault(r["area"], []).append(r)
    blocks = []
    for area in sorted(areas, key=lambda a: int(a.split(" ", 1)[0])):
        trs = []
        for r in areas[area]:
            flag = f'<br><small>{UNCONFIRMED}</small>' if unconfirmed(r) else ""
            learn = " ".join(f'<a href="{e(u)}" target="_blank" rel="noopener">{e(_link_text(u))}</a>' for u in r["urls"])
            trs.append([
                f'<b>{e(r["name"])}</b>{flag}',
                e(r["tables"]),
                f'<b>{e(r["sentinel_cost"])}</b><br><small>{e(r["sentinel_cost_note"])}</small>',
                f'<b>{"Licence-gated" if r["licence_gated"] else "Not gated"}</b><br><small>{e(r["licence_to_produce"])}</small>',
                f'<b>{e(r["event_hub"])}</b><br><small>{e(r["event_hub_how"])}</small>',
                f'<b>{e(r["api_pull"])}</b><br><small>{e(r["api_how"])}</small>',
                learn,
            ])
        blocks.append(f'<h3 class="msarea">{e(area.split(" ", 1)[1])}</h3>'
                      + table(["Source", "Tables", "Sentinel cost", "Licence", "Event Hub", "API pull", "Microsoft Learn"], trs))
    n = len(doc["rows"])
    inner = (
        f'<p>{n} Microsoft sources, one row for each thing you can switch on separately, with what Microsoft documents about each: '
        "the table it lands in, what Microsoft Sentinel charges for it, whether it needs a licence, whether Microsoft pushes it to an "
        f'Event Hub you own, and whether an API returns it. Read on Microsoft Learn on {e(doc["retrieved"])}. A row marked '
        f"<b>{UNCONFIRMED}</b> has a value Microsoft's pages did not state; that cell says unconfirmed.</p>"
        "<p><b>Event Hub</b>: direct means Microsoft pushes it to an Event Hub you own; indirect-only means only after paid Log "
        "Analytics ingestion and a data export rule. <b>Sentinel cost</b>: E5 grant means on the Microsoft 365 E5 data grant of 5 MB per "
        "user per day; free (billing page) means on Microsoft Sentinel's free data sources list; ISOC-included means native "
        "Defender data with included retention and no Sentinel ingestion.</p>"
        f'<h3 class="msarea">Dated facts behind the table</h3><ul class="msfacts">{facts}</ul>'
        + "".join(blocks))
    return section("sources-microsoft", "Microsoft sources", 'What to collect <span class="bar">where.</span>',
                   "Every Microsoft security and IT source: where it lands, what it costs and how it leaves Microsoft.", inner, "var(--teal)")


def view(edition: Edition, ctx: Ctx) -> View:
    parts = guide_parts()
    out = []
    for pid, family, ckey, _ in ROUTES:
        p = parts[pid]
        colour = FAMILY_COLOURS[ckey]
        out.append(
            f'<section class="blk srcpart" id="{e(pid)}" style="--c:{colour}"><div class="wrap">'
            f'<p class="kick" style="--c:{colour}">{e(family)}</p><h2 class="disp">{e(p["title"])}</h2>'
            f'<p class="lead">{e(p["lede"])}</p><div class="gd">{without_part_title(p["body"])}</div></div></section>'
        )
    return View("sources", "Sources", C, "03 · Build · Sources", 'One route per source, <span class="bar">each proven.</span>',
                "One part for each source Abstract sends to Microsoft Sentinel: the steps, the fields to fill and the check that it arrived.",
                [(pid, label) for pid, _, _, label in ROUTES] + [("sources-families", "Lane families"),
                                                                 ("sources-microsoft", "Microsoft sources")],
                "\n".join(out) + families_section() + microsoft_section())
