"""Plan: the source grid and option cards from window.CATALOG, the estimate, the dataflow count and the parameters export.
The page script (ui.js) fills the mounts this module lays out."""
from __future__ import annotations

from ..shell import Edition, View
from . import Ctx
from ._html import section

C = "var(--amber)"

# Example daily volumes (GB per day) the estimate uses when no discovery report is loaded. Labelled "example" on the page.
EXAMPLE_VOLUMES = {
    "CommonSecurityLog": 150, "ASimWebSessionLogs": 60, "ASimDnsActivityLogs": 30, "ASimProcessEventLogs": 25, "Syslog": 20,
    "AWSCloudTrail": 12, "OktaV2_CL": 3, "CrowdStrikeHostsV2_CL": 0.5, "ASimUserManagementActivityLogs": 0.2, "ASimAlertEventLogs": 0.01,
}

FAMILY_COLOURS = {
    "Firewalls": "var(--pink)", "Endpoint": "var(--pink)", "Identity": "var(--amber)", "Cloud": "var(--amber)",
    "Network services": "var(--teal)", "Web and proxy": "var(--teal)", "Windows": "var(--blue)", "Abstract": "var(--pink)",
}


def view(edition: Edition, ctx: Ctx) -> View:
    grid = (
        '<div id="plan-report" class="status"></div>'
        '<div class="srcgrid" id="plan-grid"><noscript><p>The source chooser needs JavaScript.</p></noscript></div>'
    )
    choose = (
        '<p class="keepnote" id="plan-keep" hidden></p>'
        '<div class="conflicts" id="plan-conflicts" aria-live="polite"></div>'
        '<div class="choose" id="plan-cards"></div>'
        '<p class="nolake" id="plan-nolake" hidden></p>'
        '<div class="why"><a href="#compare">What others do here</a><a href="#prove">How you prove it</a>'
        '<button type="button" class="linkbtn" id="plan-reset">Back to the recommendations</button></div>'
    )
    estimate = (
        '<div id="plan-est"></div>'
        '<p class="fine">A shared table such as <code>CommonSecurityLog</code> counts all its sources together: the discovery reports volume per table, '
        'not per source, so a shared table moves to the lake only when every source that writes it chooses the lake.</p>'
    )
    export = (
        '<div class="flows" id="plan-flows"></div>'
        '<div class="acts"><button type="button" class="cta" id="plan-download">Download parameters <i>↓</i></button>'
        '<button type="button" class="cta ghost" id="plan-copy">Copy plan JSON <i>⧉</i></button></div>'
        '<p class="status" id="plan-export-msg" aria-live="polite"></p>'
        '<p class="fine">The parameters file sets the routes only. Deploy it with the solution template, as the '
        '<a href="#automate">Automate</a> tab shows, and check the result with the drift check on the <a href="#prove">Prove</a> tab.</p>'
    )
    body = (
        section("plan-sources", "02 · Plan · your sources", 'Every source. <span class="bar">Its right table.</span>',
                "Each tile shows where the source lands now. Select one to see every option, with what it gives and what it costs. "
                "Tiles that read Left on Microsoft stay on Microsoft's own connectors, and we say why.", grid, C)
        + section("plan-choose", "02 · Plan", '<span id="plan-selh">Where should it land?</span>', None, choose, C)
        + section("plan-estimate", "02 · Plan · estimate", 'What it <span class="bar">costs.</span>',
                  "Microsoft's list prices for ingestion, per month, before and after your plan. Retention and commitment tiers are left out.", estimate, C)
        + section("plan-export", "02 · Plan · export", 'Take it <span class="bar">with you.</span>',
                  "Azure allows 20 dataflows on one Data Collection Rule. Your plan's count updates as you choose.", export, C)
    )
    return View("plan", "Plan", C, "02 · Plan", 'Choose with the <span class="bar">trade-offs</span> in view.',
                "Pick where each source lands. Every option says what it gives you and what it costs, and the estimate follows your choices.",
                [("plan-sources", "Your sources"), ("plan-choose", "Options"), ("plan-estimate", "Estimate"), ("plan-export", "Export")], body)
