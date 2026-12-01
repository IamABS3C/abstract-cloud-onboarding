"""Wording rules for the playbook's visible text. BANNED is copied verbatim from the Sentinel guide's build.py
(abstract-customer-os report-output/sentinel-destination-2026-11-07/guide/build.py), with the same matching rule:
an all-caps entry matches case-sensitively, anything else ignores case."""
from __future__ import annotations

import html
import re

BANNED = ["TODO", "TBD", "to confirm", "defect", "workaround", "lorem", "—", " gap", "github", "IamABS3C", "not built", "untested",
          "not yet", "unverified", "limitation"]


def visible_text(page: str) -> str:
    """The text a reader sees: scripts, styles and inline SVG removed, tags stripped, entities decoded."""
    vis = re.sub(r"<script\b.*?</script>|<style\b.*?</style>|<svg\b.*?</svg>", " ", page, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", vis))


def banned_hits(text: str) -> list[str]:
    return [b for b in BANNED if (b in text if b.isupper() else b.lower() in text.lower())]


# Internal names that never reach a public page (product code names, test environments, lab accounts and resources).
INTERNAL = ["ASTRO", "QA1", "AliensFault", "AZFault", "abstract-sentinel-solution-lab", "rdkarswaom2d2", "35939e4f"]


def internal_hits(text: str) -> list[str]:
    return [n for n in INTERNAL if (re.search(rf"\b{re.escape(n)}\b", text) if n.isupper() else n.lower() in text.lower())]


RENDERED_MS_FIELDS = ("name", "tables", "sentinel_cost", "sentinel_cost_note", "licence_to_produce", "event_hub", "event_hub_how",
                      "api_pull", "api_how")


def allowed_visible() -> list[str]:
    """The closed set of exact strings the page may show although they hold a banned word. Two sources, both read, never typed:
    the guided installer's clone command (the mirror's URL, from tools/templates/links.MIRROR) and the Microsoft source catalog's
    own values that name GitHub, a Microsoft source in its own right. Anything else with a banned word still fails."""
    import json
    from pathlib import Path
    from urllib.parse import urlparse

    from .guide_content import CLI_CLONE, INSTALLER_CLONE

    out = {line for cmd in (INSTALLER_CLONE, CLI_CLONE) for line in cmd.splitlines() if banned_hits(line)}
    doc = json.loads((Path(__file__).resolve().parent / "microsoft_sources.json").read_text(encoding="utf-8"))
    for row in doc["rows"]:
        # Only the fields the Sources view renders (views/sources.MS_FIELDS), and never a value that is the bare word itself.
        out |= {v for k, v in row.items() if k in RENDERED_MS_FIELDS and isinstance(v, str) and banned_hits(v) and len(v) > 12}
        out |= {urlparse(u).netloc for u in row["urls"] if banned_hits(urlparse(u).netloc)}  # a non-Learn source's link text
    return sorted(out, key=len, reverse=True)


def page_banned_hits(text: str) -> list[str]:
    """banned_hits on a page's visible text after the allowed exact strings are taken out."""
    for s in allowed_visible():
        text = text.replace(s, " ")
    return banned_hits(text)
