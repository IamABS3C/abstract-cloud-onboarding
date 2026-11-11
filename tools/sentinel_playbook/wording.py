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
