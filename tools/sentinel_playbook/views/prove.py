"""Prove: the acceptance rule, the guide's verify queries, and a drift check of the live rule against the exported plan."""
from __future__ import annotations

from ..guide_content import PARSER_KQL, VERIFY_KQL
from ..shell import Edition, View
from . import Ctx
from ._html import beside, code, section, shot, steps

C = "var(--blue)"

DRIFT_CMD = ("az monitor data-collection rule show \\\n  --resource-group <resource-group> --name <data-collection-rule> \\\n"
             "  --query dataFlows -o json > dataflows.json")


def view(edition: Edition, ctx: Ctx) -> View:
    rule = (
        '<div class="rule">'
        '<div><span class="eq">Σ sent</span><p>Total sent by the destination</p></div><b>=</b>'
        '<div><span class="eq">Σ rows</span><p>Total rows across the tables</p></div>'
        '<div class="and"><span class="eq">0</span><p>Rows in <code>DCRLogErrors</code></p></div>'
        '</div>'
        '<p class="fine">The rule: total sent by the destination equals total rows across the tables, and the DCRLogErrors table is empty. '
        'Each event is counted once: with <b>One copy</b> and <b>Store each vendor event once</b> on, every event sits in exactly one table.</p>'
    )
    how = steps([
        ("Open Logs in KQL mode", "Open Logs on your Sentinel workspace. If it opens in chat mode, switch it to KQL mode first.", None),
        ("Run the acceptance queries", "The first query lists Abstract rows per table for the last hour. The second must return nothing.", None),
        ("Add up and compare", "Add the rows across the tables, plus <code>AbstractLake_CL</code> if your plan uses the lake, and compare with the "
         "events Abstract sent to the destination in the same hour.", None),
        ("Done when", "The two totals match and <code>DCRLogErrors</code> returns no rows.", None),
    ])
    note = ('<p class="fine"><code>AWSCloudTrail</code>, <code>OktaV2_CL</code> and <code>CrowdStrikeHostsV2_CL</code> also count rows from '
            "Microsoft's own connector for that vendor, if it is still on. The <code>isnotempty(acs_type)</code> filter leaves out the validation record.</p>")
    accept = beside(how, shot(ctx.shots.get("ms-logs-abstract"), "Logs in KQL mode with Abstract rows in AbstractEventLogs_CL", "Example Azure tenant · Logs in KQL mode, Abstract rows")
                    + shot(ctx.shots.get("ms-logs-errors"), "Logs showing an empty DCRLogErrors result", "Example Azure tenant · DCRLogErrors, no rows"))
    drift_how = steps([
        ("Read the live rule", "Run the command with your resource group and rule name. It prints the rule's dataflows.", None),
        ("Paste it here", "The check reads the output streams and compares them with the plan, one stream per dataflow.", None),
        ("Choose the plan", "The parameters file you deployed, or leave it empty to use the plan in this browser.", None),
    ])
    drift_ui = (
        '<div class="drift">'
        '<label for="drift-flows"><b>dataFlows</b>, the command\'s output</label>'
        '<textarea id="drift-flows" rows="6" spellcheck="false" placeholder="[ { &quot;streams&quot;: [...], &quot;outputStream&quot;: ... } ]"></textarea>'
        '<label for="drift-params"><b>Parameters file</b> (optional)</label>'
        '<input type="file" id="drift-params" accept=".json,application/json">'
        '<div class="acts"><button type="button" class="cta" id="drift-run">Check for drift <i>→</i></button></div>'
        '<div id="drift-result" class="status" aria-live="polite"></div>'
        '</div>'
    )
    body = (
        section("prove-rule", "04 · Prove", 'Nothing lost, <span class="bar">counted.</span>', None, rule, C)
        + section("prove-check", "Acceptance check", 'Run it in <span class="bar">Logs.</span>', None,
                  accept + code(VERIFY_KQL, "KQL · acceptance queries") + note, C)
        + section("prove-parser", "One view", 'Every Abstract event, <span class="bar">wherever it landed.</span>',
                  "The Abstract solution's parser reads every route's table and names the table each event came from.", code(PARSER_KQL), C)
        + section("prove-drift", "Drift check", 'The rule still matches <span class="bar">the plan.</span>',
                  "Someone can edit a Data Collection Rule after the deployment. Compare the live rule's dataflows with the parameters file your plan exported.",
                  beside(drift_how + code(DRIFT_CMD, "Azure CLI"), drift_ui + shot(ctx.shots.get("ms-dcr-json"), "A data collection rule's JSON view",
                                                                               "Example Azure tenant · the rule's JSON view")), C)
        + section("prove-cutover", "Moving a source", "Turning off Microsoft's <span class=\"bar\">own connector.</span>",
                  "If a Microsoft connector already collects a source you route through Abstract, run both for a day, compare the counts, then turn the "
                  "Microsoft connector off. Until then the same events are stored twice.", "", C)
        + '<div data-hook="prove-workbooks"></div>'
    )
    return View("prove", "Prove", C, "04 · Prove", 'Prove <span class="bar">nothing was lost.</span>',
                "One rule, two queries and a drift check: every event the destination sent is a row in a table, and Azure refused none.",
                [("prove-rule", "The rule"), ("prove-check", "Acceptance check"), ("prove-parser", "Every Abstract event"),
                 ("prove-drift", "Drift check"), ("prove-cutover", "Moving a source")], body)
