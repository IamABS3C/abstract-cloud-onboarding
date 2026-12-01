"""Prove: the acceptance rule, the guide's verify queries, and a drift check of the live rule against the exported plan."""
from __future__ import annotations

from html import escape as e

from .. import families as fam
from ..guide_content import PARSER_KQL, VERIFY_KQL, analytics_rules
from ..shell import Edition, View
from . import Ctx
from ._guide import fig, figs, gcode, kv
from ._guide import step as gstep
from ._guide import steps as gsteps
from ._html import beside, code, section, shot, steps

C = "var(--blue)"

DRIFT_CMD = ("az monitor data-collection rule show \\\n  --resource-group <resource-group> --name <data-collection-rule> \\\n"
             "  --query dataFlows -o json > dataflows.json")


ABSTRACT_KQL = ("// Abstract rows in the last hour (the validation record has no acs_type)\nAbstractEventLogs_CL\n"
                "| where ingestion_time() > ago(1h) and isnotempty(acs_type)\n| summarize Rows = count(), Last = max(TimeGenerated)")
ERRORS_KQL = ("// Anything Azure refused, last 4 hours, per rule (must be empty)\nDCRLogErrors\n| where TimeGenerated > ago(4h)\n"
              "| summarize Rows = count() by _ResourceId, OperationName, Message")


def verify_checklist(ctx: Ctx) -> str:
    """The one checklist every deployment route ends at."""
    descs, _ = fam.load()
    tables = fam.tables_by_family()
    fam_rows = [(f, f"{e(descs[f])}<br>" + ", ".join(f"<code>{e(t)}</code>" for t in tables[f])) for f in fam.ORDER]
    fam_kql = "".join(gcode(fam.family_kql(f), f"KQL · {f} family") for f in fam.ORDER)
    rules = [(i, e(n)) for i, n in analytics_rules()]
    unmarked = sorted({t for ts in tables.values() for t in ts if fam.marker(t) is None})
    keep = ", ".join(f'"{i}"' for i, _ in analytics_rules())
    items = [
        gstep("verify-s1", "1", "The connector page shows Connected", "Your Sentinel administrator",
              ("Microsoft Defender portal", "Microsoft Sentinel", "Configuration", "Data connectors"),
              "<p>Select <b>Abstract Security (Security Data Pipeline)</b>. As its description says, the status counts Abstract "
              "rows in every table the solution writes. In the lab capture below, Last data received still read -- while the status read "
              "Connected and the chart showed data.</p>"
              + figs(fig("ms-connector-abstract", "Data connectors: the Abstract Security connector with status Connected, its description "
                                                   "and the Data received chart")),
              "The status reads Connected."),
        gstep("verify-s2", "2", "Rows in AbstractEventLogs_CL", "Your Sentinel administrator",
              ("Your Sentinel workspace", "Logs", "KQL mode"),
              "<p>Run this in KQL mode. The validation record Abstract sends when the destination is created has only "
              "<code>message</code> filled, so the filter leaves it out.</p>" + gcode(ABSTRACT_KQL, "KQL"),
              "Rows is more than zero within 20 minutes of the first route."),
        gstep("verify-s3", "3", "Rows in each family you turned on", "Your Sentinel administrator",
              ("Your Sentinel workspace", "Logs", "KQL mode"),
              "<p>Each lane family writes the tables below. Run the query for each family you deployed, after Abstract routes a source "
              "of that family. " + ", ".join(f"<code>{e(t)}</code>" for t in unmarked) + " have no Abstract marker, so the query also "
              "counts rows from Microsoft's own connector for that vendor if it is on. The main family's ASIM routes are in the "
              '<a href="#prove-check">acceptance check</a>.</p>'
              + kv(fam_rows, ("Family", "Tables")) + fam_kql
              + figs(fig("ms-tables", "Tables: the workspace's tables by tier, and the five tables with the most daily ingestion, "
                                      "AbstractEventLogs_CL and four ASim tables")),
              "Each table of each family you routed has rows."),
        gstep("verify-s4", "4", "DCRLogErrors is empty", "Your Sentinel administrator", ("Your Sentinel workspace", "Logs", "KQL mode"),
              "<p>Every rule the deployment made, the main rule and each family rule, records the rows Azure refuses in "
              "<code>DCRLogErrors</code>. <code>_ResourceId</code> names the rule.</p>" + gcode(ERRORS_KQL, "KQL"),
              "The query returns no rows."),
        gstep("verify-s5", "5", "The analytics rules you want are on", "Your Sentinel administrator",
              ("Microsoft Defender portal", "Microsoft Sentinel", "Configuration", "Analytics"),
              "<p><b>Every deployment sets each Abstract rule on or off from <code>enabledAnalyticsRules</code></b>, and its default is "
              "none. A rule you turn on here is turned off by the next deployment unless it is in that list, so list every rule you want "
              f"on, in the form's Content tab, the installer's answers or the parameters file. All six: <code>[{e(keep)}]</code>.</p>"
              + kv(rules, ("Value", "Rule"))
              + figs(fig("ms-analytics-active", "Analytics: 6 active rules, and the rule templates filtered to Abstract, each marked IN USE")),
              "Active rules lists each rule you listed, and no other Abstract rule."),
    ]
    return ('<div class="gd">' + gsteps(items) + "</div>")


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
        section("prove-verify", "04 · Prove · checklist", 'Verify the <span class="bar">deployment.</span>',
                "Every route ends here: the connector, the rows in each table, the refusals and the analytics rules.",
                verify_checklist(ctx), C)
        + section("prove-rule", "Prove · the count", 'Nothing lost, <span class="bar">counted.</span>', None, rule, C)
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
                "The checklist every route ends at, then one rule, two queries and a drift check: every event the destination sent is a row in a "
                "table, and Azure refused none.",
                [("prove-verify", "Verify the deployment"), ("prove-rule", "The rule"), ("prove-check", "Acceptance check"), ("prove-parser", "Every Abstract event"),
                 ("prove-drift", "Drift check"), ("prove-cutover", "Moving a source")], body)
