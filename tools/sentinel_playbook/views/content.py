"""Content: Abstract's own Sentinel content, installed by the Build deployment, and the access its playbooks need."""
from __future__ import annotations

from ..guide_bridge import guide_parts
from ..shell import Edition, View
from . import Ctx
from ._html import shot

C = "var(--amber)"

# The two workbooks the solution adds for running the feed. The screenshots come in through the content-workbooks slot.
WORKBOOKS = (
    '<h3>One workbook to watch the feed</h3>'
    '<p>Open <b>Abstract Security for Microsoft Sentinel</b> in <b>Microsoft Sentinel</b> &rsaquo; <b>Workbooks</b> &rsaquo; '
    '<b>My workbooks</b>. It reads every Abstract event wherever the solution stored it, through the <code>ASim_AbstractEvent</code> '
    'function, and its filters (time range, vendor, table and Abstract source) apply to every tab. Click a row in any grid to open '
    'its events.</p>'
    '<ul>'
    '<li><b>Overview</b>: events, sources, tables, users, failed or denied events, open Abstract incidents and refused rows, with the '
    'volume over time.</li>'
    '<li><b>Sources &amp; coverage</b>: each source\'s volume, trend and minutes since its last event, how often it fills the fields '
    'detections rely on, which ASIM schemas carry Abstract events, and the values outside ASIM to raise with Abstract.</li>'
    '<li><b>Data health</b>: rows the Data Collection Rule refused, sources that went silent or dropped, the delay from event to '
    'stored, and events stored twice.</li>'
    '<li><b>Security activity</b>: sign-ins (with failures by user and address), administrative changes, network sessions, DNS and '
    'web traffic.</li>'
    '<li><b>Detections &amp; response</b>: Abstract alerts and incidents in Sentinel, findings Abstract delivered, and the false or '
    'benign positives to tune at source.</li>'
    '<li><b>Cost &amp; volume</b>: billable ingestion by table and an estimate at Azure list prices for East US. Every dollar figure '
    'is an estimate.</li></ul>'
)


def view(edition: Edition, ctx: Ctx) -> View:
    p = guide_parts()["content"]
    hook = ctx.slots.get("content-workbooks", "")
    figs = (shot(ctx.shots.get("wb-overview"), "The Abstract Security for Microsoft Sentinel workbook, Overview tab",
                 "Overview: the totals, volume by table and results over time, with the filters every tab shares")
            + shot(ctx.shots.get("wb-sources"), "The Sources & coverage tab",
                   "Sources & coverage: freshness and field coverage per source, ASIM schemas, and values outside ASIM"))
    body = (f'<section class="blk"><div class="wrap gd">{p["body"]}'
            f'<div id="content-workbooks" data-hook="content-workbooks">{WORKBOOKS}{figs}{hook}</div></div></section>')
    return View("content", "Content", C, "03 · Build · Content", 'Rules, workbooks and playbooks, <span class="bar">on.</span>', p["lede"],
                list(p["toc"]), body)
