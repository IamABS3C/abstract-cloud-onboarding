"""Content: Abstract's own Sentinel content, installed by the Build deployment, and the access its playbooks need."""
from __future__ import annotations

from ..guide_bridge import guide_parts
from ..shell import Edition, View
from . import Ctx

C = "var(--amber)"


def view(edition: Edition, ctx: Ctx) -> View:
    p = guide_parts()["content"]
    hook = ctx.slots.get("content-workbooks", "")
    body = (f'<section class="blk"><div class="wrap gd">{p["body"]}'
            f'<div id="content-workbooks" data-hook="content-workbooks">{hook}</div></div></section>')
    return View("content", "Content", C, "03 · Build · Content", 'Rules, workbooks and playbooks, <span class="bar">on.</span>', p["lede"],
                list(p["toc"]), body)
