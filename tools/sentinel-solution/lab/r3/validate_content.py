#!/usr/bin/env python3
"""Round 3: run every analytics rule and hunting query as DEPLOYED (read from a scratch workspace the template deployed)
against a workspace with real Abstract data. Reads only.

  python tools/sentinel-solution/lab/r3/validate_content.py --source-rg <scratch rg> --target-ws <customerId> \
      --evidence 222-content-queries.json [--days 7]

Each rule runs twice: exactly as deployed (its own lookback), and with the time window widened to --days so a rule that
looks back one hour still meets data. Parse or run errors count as failures; zero rows is recorded, not a failure (a
detection that found nothing in the lab data is not broken), and every zero is listed so it can be read.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "evidence"
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"


def az_json(args):
    r = subprocess.run(["az", *args, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-600:])
    return json.loads(r.stdout)


def run(ws, q, days):
    t = time.time()
    r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", ws, "--timespan", f"P{days}D",
                        "--analytics-query", q, "-o", "json"], capture_output=True, text=True)
    ms = int((time.time() - t) * 1000)
    if r.returncode:
        m = re.findall(r'"message": "([^"]+)"', r.stderr)
        return None, (m[-1] if m else r.stderr.strip()[-300:]), ms
    return len(json.loads(r.stdout)), None, ms


def widen(q, days):
    return re.sub(r"let lookback = [0-9]+[hd];", f"let lookback = {days}d;", q)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-rg", required=True)
    ap.add_argument("--target-ws", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args()
    ws = az_json(["monitor", "log-analytics", "workspace", "list", "-g", a.source_rg])[0]
    base = f"https://management.azure.com{ws['id']}"
    rules = az_json(["rest", "--method", "get", "--url", f"{base}/providers/Microsoft.SecurityInsights/alertRules?api-version=2024-09-01"])["value"]
    searches = az_json(["rest", "--method", "get", "--url", f"{base}/savedSearches?api-version=2020-08-01"])["value"]
    rows = []
    for r in rules:
        p = r["properties"]
        if r.get("kind") != "Scheduled" or not p.get("displayName", "").startswith("Abstract"):
            continue
        n, err, ms = run(a.target_ws, p["query"], a.days)
        n2, err2, ms2 = run(a.target_ws, widen(p["query"], a.days), a.days)
        rows.append({"kind": "analytics rule", "name": p["displayName"], "as_deployed": {"rows": n, "error": err, "ms": ms},
                     f"lookback_{a.days}d": {"rows": n2, "error": err2, "ms": ms2}})
    for s in searches:
        p = s["properties"]
        if p.get("category") not in ("Hunting Queries", "ASIM") or "Abstract" not in (p.get("displayName", "") + s["name"]):
            continue
        q = p["query"]
        if p["category"] == "ASIM":
            # The body declares the function and calls it; the target workspace already has one of that name.
            q = q.replace("ASim_AbstractEvent", "ASim_AbstractEvent_r3check")
        n, err, ms = run(a.target_ws, q, a.days)
        rows.append({"kind": "hunting query" if p["category"] == "Hunting Queries" else "parser function body",
                     "name": p["displayName"], "as_deployed": {"rows": n, "error": err, "ms": ms}})
    runs = [x for r in rows for k, x in r.items() if isinstance(x, dict)]
    failed = [r["name"] for r in rows if any(isinstance(x, dict) and x["error"] for x in r.values())]
    doc = {"what": "Every Abstract analytics rule and hunting query as deployed by the round 3 template (read back from the "
                   f"scratch workspace in {a.source_rg}), run against the lab workspace with real Abstract data, "
                   f"last {a.days} days. Rules also run with the lookback widened to {a.days} days.",
           "source_workspace": ws["name"], "target_workspace_customer_id": a.target_ws,
           "counts": {"rules": sum(r["kind"] == "analytics rule" for r in rows),
                      "hunting_queries": sum(r["kind"] == "hunting query" for r in rows),
                      "parser": sum(r["kind"] == "parser function body" for r in rows),
                      "query_runs": len(runs), "runs_failed": sum(1 for x in runs if x["error"]),
                      "runs_with_rows": sum(1 for x in runs if x["rows"])},
           "failed": failed, "results": rows}
    (EVIDENCE / a.evidence).write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc["counts"]), "failed:", failed)
    for r in rows:
        print(f"{r['kind']:22} {r['name'][:60]:60} " + "  ".join(f"{k}={v['rows']}{' ERR ' + v['error'][:80] if v['error'] else ''}"
                                                                  for k, v in r.items() if isinstance(v, dict)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
