"""Content: Abstract's own Sentinel content, installed by the Build deployment, and the access its playbooks need."""
from __future__ import annotations

from ..guide_bridge import guide_parts
from ..shell import Edition, View
from . import Ctx
from ._guide import fig, figs
from ._html import shot

# What the solution installs, as the Defender portal shows it (lab, 2026-12-01). The Content hub badge: measured, the package's
# isDeprecated is empty and the lab's Content hub catalog (1,057 packages, read 2026-12-01) has no Abstract listing; that the badge
# follows from installing outside the catalog is inferred, so the page says "appears".
PORTAL = (
    '<section class="part" id="content-portal"><p class="kicker">In the Defender portal</p><h3>What the solution installs</h3>'
    '<p class=lead>Where to find each item after any route. Microsoft Sentinel in the Azure portal is supported until 31 March 2027; '
    'these screenshots are from the Microsoft Defender portal.</p>'
    '<p><b>Content hub shows the solution as DEPRECATED.</b> The package does not mark itself deprecated: its '
    '<code>isDeprecated</code> property is empty. Microsoft\'s Content hub catalog has no Abstract listing: the solution is '
    'installed by its own deployment, not from the catalog. Content hub appears to show this badge for any solution installed '
    'from a file rather than from its catalog; Microsoft has not confirmed that. The badge is Content hub\'s, not the package\'s: the same '
    'panel names Abstract Security as the provider and the support contact, and version 4.1.0 as installed.</p>'
    + figs(fig("ms-hub-abstract", "Content hub: Abstract Security for Microsoft Sentinel 4.1.0, Installed, with the DEPRECATED badge, "
                                  "and its contents: 6 analytics rules, 1 data connector, 4 hunting queries, 1 parser, 3 playbooks, 2 workbooks"),
           fig("ms-hunting", "Hunting filtered to Abstract: the four Abstract hunting queries, each listed twice"),
           fig("ms-workbooks", "Workbooks, My workbooks, cropped to the two the solution installs: Abstract Security - Sentinel "
                               "Discovery and Abstract Security for Microsoft Sentinel, with Content hub as their source"))
    + '<p class="fine">Hunting lists each Abstract query twice while the workspace holds four saved searches. It appears to list both '
      'the installed query and its content template.</p></section>'
)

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
    wb_figs = (shot(ctx.shots.get("wb-overview"), "The Abstract Security for Microsoft Sentinel workbook, Overview tab",
                 "Overview: the totals, volume by table and results over time, with the filters every tab shares")
            + shot(ctx.shots.get("wb-sources"), "The Sources & coverage tab",
                   "Sources & coverage: freshness and field coverage per source, ASIM schemas, and values outside ASIM"))
    body = (f'<section class="blk"><div class="wrap gd">{p["body"]}'
            f'<div id="content-workbooks" data-hook="content-workbooks">{WORKBOOKS}{wb_figs}{hook}</div>{PORTAL}</div></section>')
    return View("content", "Content", C, "03 · Build · Content", 'Rules, workbooks and playbooks, <span class="bar">on.</span>', p["lede"],
                list(p["toc"]) + [("content-portal", "In the Defender portal")], body)
