#!/usr/bin/env python3
"""Lab only, read-only: run the store-once tiles, rule queries and connector status query in their old and new forms against
the live workspace, over the same time span, and print both results.

The new parser is inlined under another name because the deployed ASim_AbstractEvent would otherwise shadow it, so this
measures the query text a redeploy would install. Old = what the content pack and the earlier rule files say.
Usage: measure_store_once.py <workspace-customer-id> <timespan, e.g. PT1H>
"""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
S = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
sys.path.insert(0, str(REPO / "tools" / "sentinel-solution"))
import build_content as bc  # noqa: E402

WS, SPAN = sys.argv[1], sys.argv[2]
NEW_PARSER = (S / "content/parsers/ASim_AbstractEvent.kql").read_text().replace("__ABSTRACT_READ_ASIM__", "true") \
    .replace("__ABSTRACT_NATIVE_VENDORS__", '["okta"]').replace("ASim_AbstractEvent", "NewAbstractParser")
NEW_PARSER = "\n".join(line for line in NEW_PARSER.splitlines() if not line.startswith("//")).rsplit("NewAbstractParser", 1)[0]
PACK = json.loads(bc.PACK.read_text())


def run(kql, span=SPAN):
    r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", WS, "--analytics-query", kql, "-t", span, "-o", "json"],
                       capture_output=True, text=True)
    if r.returncode:
        return "ERROR " + r.stderr.strip()[:400]
    return [{k: v for k, v in row.items() if k != "TableName"} for row in json.loads(r.stdout)]


def new_form(q):
    return NEW_PARSER + "\n" + bc.read_parser(q).replace("ASim_AbstractEvent", "NewAbstractParser")


def params(q):
    return q.replace("{PricePerGB}", "4.3").replace("{SourceGBPerDay}", "0")


def tile_queries():
    for r in PACK["resources"]:
        if r["type"] == "Microsoft.Insights/workbooks":
            data = json.loads(r["properties"]["serializedData"])
            if r["name"].split("'")[-2] == bc.DROP_WORKBOOK:
                continue
            for tile in bc.walk(data):
                q = tile.get("query")
                if isinstance(q, str) and "AbstractEventLogs_CL" in q:
                    yield r["properties"]["displayName"], tile.get("title") or tile.get("name"), q
        if r["type"].endswith("savedSearches") and "DailyValue" in r["name"]:
            yield "Hunting", r["properties"]["displayName"], r["properties"]["query"]


seen = set()
for book, title, q in tile_queries():
    if q in seen:
        continue
    seen.add(q)
    print(f"### {book} / {title}")
    print("  old:", json.dumps(run(params(q.replace("| render timechart", "| summarize Bins = count(), Total = sum(toreal(column_ifexists('Events', column_ifexists('Ingested into Sentinel', 0))))").replace("| render barchart", "").replace("| render piechart", ""))))[:400])
    print("  new:", json.dumps(run(params(new_form(q).replace("| render timechart", "| summarize Bins = count(), Total = sum(toreal(column_ifexists('Events', column_ifexists('Ingested into Sentinel', 0))))").replace("| render barchart", "").replace("| render piechart", ""))))[:400])

print("\n### Rules and connector tile: rows the OLD and NEW forms can see for Okta")
RULES = S / "content" / "rules"
OLD_AUTH = subprocess.run(["git", "-C", str(REPO), "show", f"b279f76:{(RULES / 'auth-failures-then-success.kql').relative_to(REPO)}"],
                          capture_output=True, text=True, check=True).stdout
NEW_AUTH = (RULES / "auth-failures-then-success.kql").read_text()


def auth_leg(text):
    text = text.replace("ago(lookback)", "ago(2d)").replace("__ABSTRACT_NATIVE_VENDORS__", '["okta"]')
    head = text[:text.index("let failures")]
    return head + "\nauth | summarize Rows = count(), OktaRows = countif(EventProduct in~ ('Okta')), Failures = countif(EventResult == 'Failure')"


print("  auth rule, old:", json.dumps(run(auth_leg(OLD_AUTH), "P2D")))
print("  auth rule, new:", json.dumps(run(auth_leg(NEW_AUTH), "P2D")))
OLD_ROWS = ("union isfuzzy=true (AbstractEventLogs_CL | project TimeGenerated), (union isfuzzy=true "
            + ", ".join(bc.ASIM_TABLES) + " | where isnotnull(AdditionalFields.AbstractEventId) | project TimeGenerated)")
NEW_ROWS = bc.ABSTRACT_ROWS.replace("__ABSTRACT_NATIVE_VENDORS__", '["okta"]')
print("  connector rows, old:", json.dumps(run(OLD_ROWS + " | count", "P2D")))
print("  connector rows, new:", json.dumps(run(NEW_ROWS + " | count", "P2D")))
