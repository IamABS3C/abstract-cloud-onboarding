"""Content: Abstract's own Sentinel content, installed by the Build deployment, and the access its playbooks need."""
from __future__ import annotations

from ..guide_bridge import guide_parts
from ..shell import Edition, View
from . import Ctx
from ._html import shot

C = "var(--amber)"

# The two workbooks the solution adds for running the feed. The screenshots come in through the content-workbooks slot.
WORKBOOKS = (
    '<h3>Two workbooks to watch the feed</h3>'
    '<p>Open them in <b>Microsoft Sentinel</b> &rsaquo; <b>Workbooks</b> &rsaquo; <b>My workbooks</b>.</p>'
    '<ul>'
    '<li><b>Abstract Security - Data Health</b> shows the rows Abstract wrote to each table every hour, across the Abstract table, '
    'the ASim tables and the vendor tables, and what Azure refused, by operation and stream. A tile at the top is green when '
    'nothing was refused. A table that stops growing while Abstract still sends is the first sign of a problem.</li>'
    '<li><b>Abstract Security - Cost by Table</b> shows what each table ingested, from the <code>Usage</code> table, and an '
    'estimate of what that costs at Azure list prices for East US. It cannot read a table\'s plan, so choose the plan at the top '
    '(Analytics by default). Every dollar figure is an estimate.</li></ul>'
)


def view(edition: Edition, ctx: Ctx) -> View:
    p = guide_parts()["content"]
    hook = ctx.slots.get("content-workbooks", "")
    figs = (shot(ctx.shots.get("wb-data-health"), "The Data Health workbook in Microsoft Sentinel",
                 "Data Health: the refused-rows tile and rows per table per hour")
            + shot(ctx.shots.get("wb-cost-by-table"), "The Cost by Table workbook in Microsoft Sentinel",
                   "Cost by Table: ingestion by table, with the plan chosen at the top (estimates)"))
    body = (f'<section class="blk"><div class="wrap gd">{p["body"]}'
            f'<div id="content-workbooks" data-hook="content-workbooks">{WORKBOOKS}{figs}{hook}</div></div></section>')
    return View("content", "Content", C, "03 · Build · Content", 'Rules, workbooks and playbooks, <span class="bar">on.</span>', p["lede"],
                list(p["toc"]), body)
