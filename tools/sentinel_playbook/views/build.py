"""Build: the guide's Foundation, carried over whole. Prerequisites, the one deployment's form tabs, connecting Abstract, and the
Register-first and Load-file alternatives."""
from __future__ import annotations

from ..guide_bridge import guide_parts, without_part_title
from ..shell import Edition, View
from . import Ctx

C = "var(--pink)"


def view(edition: Edition, ctx: Ctx) -> View:
    p = guide_parts()["foundation"]
    body = f'<section class="blk"><div class="wrap gd">{without_part_title(p["body"])}</div></section>'
    return View("build", "Build", C, "03 · Build", 'Set up once, <span class="bar">per workspace.</span>', p["lede"], list(p["toc"]), body)
