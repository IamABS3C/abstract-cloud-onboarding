"""Sources: one part per proven route, in the guide's order. Each part opens with a short family header in the playbook's colours."""
from __future__ import annotations

from html import escape as e

from ..guide_bridge import guide_parts, without_part_title
from ..shell import Edition, View
from . import Ctx
from .plan import FAMILY_COLOURS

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
                [(pid, label) for pid, _, _, label in ROUTES], "\n".join(out))
