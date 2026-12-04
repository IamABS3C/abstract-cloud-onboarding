#!/usr/bin/env python3
"""Live gate for abstract-sentinel.json: run every query tile and every query parameter against a real workspace.

    python3 hub_gate.py --workspace <customerId GUID> --workspace-resource <its resource id> \
        [--compare-resource <another workspace's resource id> ...] [--days 7] [--out gate.json]

Fails (exit 1) on any query error, and on any empty tile that is not in EXPECTED_EMPTY. A tile in EXPECTED_EMPTY may return
nothing because nothing is the good outcome (no refused rows, no duplicates); its reason is printed with the result.
The click-through parameters get a real value found in the workspace, so the drill-down grids are run too.
Azure Resource Graph tiles run through `az graph query` on the workspace's subscription; the Compare workspaces tiles run
over --workspace plus every --compare-resource, as the workbook does when several workspaces are picked.
Needs `az login` with read access to the workspace. Reads only.
"""
import argparse, base64, datetime as dt, json, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
WB = HERE / "abstract-sentinel.json"
PRICES = REPO / "tools" / "sentinel_playbook" / "prices.json"
sys.path.insert(0, str(HERE))
import hub  # noqa: E402

EXPECTED_EMPTY = {
    "h-refused": "no Data Collection Rule error on the Abstract stream is the healthy result",
    "h-duplicates": "no event stored twice in one table is the healthy result",
    "d-tune": "empty until someone closes an Abstract incident as a false or benign positive",
    "d-upstream": "empty until a route from the Abstract Findings source delivers findings to this workspace (none in the lab: "
                  "QA1 raises about 37 million findings a day, so an unfiltered route is not safe there)",
    "h-split": "no Defender portal split rule writes to this workspace (h-routes lists no workspace transformation rule)",
    "cw-errors": "no Data Collection Rule error on the Abstract stream in any picked workspace is the healthy result",
}
# Empty is accepted for these only when the probe, run over the same window, returns 0: the probe proves the reason.
EXPECTED_EMPTY_IF = {
    "a-auth-geo": (f"{hub.BASE}\n| where {hub.AUTH} and {hub.FAILED} and {hub.LOCATABLE}\n| count",
                   "no failed sign-in came from a public address with a location (private and RFC 5737 addresses are excluded)"),
}
PROBES = {
    "SelectedSource": "summarize n = count() by v = Source | top 1 by n",
    "SelectedUser": "where isnotempty(ActorUsername) | summarize n = count() by v = ActorUsername | top 1 by n",
    "SelectedIp": "where isnotempty(SrcIpAddr) | summarize n = count() by v = SrcIpAddr | top 1 by n",
}


def az_query(ws, q, days, more=()):
    t = time.time()
    extra = ["--workspaces", *more] if more else []
    r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", ws, *extra, "--timespan", f"P{days}D",
                        "--analytics-query", q, "-o", "json"], capture_output=True, text=True)
    ms = int((time.time() - t) * 1000)
    if r.returncode:
        m = re.findall(r'"message": "([^"]+)"', r.stderr)
        return None, (m[-1] if m else r.stderr.strip()[-300:]), ms
    return json.loads(r.stdout), None, ms


def arg_query(subscription, q):
    t = time.time()
    r = subprocess.run(["az", "graph", "query", "-q", q, "--subscriptions", subscription, "--first", "1000", "-o", "json"],
                       capture_output=True, text=True)
    ms = int((time.time() - t) * 1000)
    if r.returncode:
        m = re.findall(r'"message": "([^"]+)"', r.stderr)
        return None, (m[-1] if m else r.stderr.strip()[-300:]), ms
    return json.loads(r.stdout).get("data", []), None, ms


def metrics_query(item, subscription, rules_query, days, workspace_resource=""):
    """A metrics tile (type 10): the picked Data Collection Rules (the Rules parameter's Resource Graph query), each metric
    summed over the window. Rows = rules with at least one value; the totals go in the sample."""
    t = time.time()
    rules, err, _ = arg_query(subscription, rules_query.replace("{Workspace}", workspace_resource))
    if err:
        return None, err, int((time.time() - t) * 1000)
    names = [m["metric"].split("--", 1)[1] for m in item["content"]["metrics"]]
    now = dt.datetime.now(dt.timezone.utc)
    start = (now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = now.strftime("%Y-%m-%dT%H:%M:%SZ")   # without an end time Azure returns one hour from the start
    rows = []
    for rule in rules:
        r = subprocess.run(["az", "monitor", "metrics", "list", "--resource", rule["id"], "--metrics", *names, "--aggregation", "Total",
                            "--interval", "PT1H", "--start-time", start, "--end-time", end, "-o", "json"], capture_output=True, text=True)
        if r.returncode:
            m = re.findall(r'"message": "([^"]+)"', r.stderr)
            return None, (m[-1] if m else r.stderr.strip()[-300:]), int((time.time() - t) * 1000)
        totals = {v["name"]["value"]: sum((d.get("total") or 0) for ts in v.get("timeseries", []) for d in ts.get("data", []))
                  for v in json.loads(r.stdout).get("value", [])}
        if any(totals.values()):
            rows.append({"rule": rule["id"].rsplit("/", 1)[1], **totals})
    return rows, None, int((time.time() - t) * 1000)


def customer_id(resource_id):
    r = subprocess.run(["az", "monitor", "log-analytics", "workspace", "show", "--ids", resource_id, "--query", "customerId", "-o", "tsv"],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def price_rows():
    prices = json.loads(PRICES.read_text())
    return ", ".join(f'"{t.capitalize()}", {v["ingest_per_gb"]}' for t, v in prices["tiers"].items())


TABLE = "'*'"   # --table: the Table filter's value, to run the gate as a workspace on the default route would see it


def fill(q, values, days):
    end = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    start = end - dt.timedelta(days=days)
    grain = "1h" if days <= 7 else "1d"
    subs = {"{Vendor}": "'*'", "{Table}": TABLE, "{Dataset}": "'*'", "{DefaultPlan}": "Analytics",
            "{TimeRange:grain}": grain, "{TimeRange:start}": f"datetime({start.isoformat()})",
            "{TimeRange:end}": f"datetime({end.isoformat()})", "__PRICE_ROWS__": price_rows()}
    subs.update({"{" + k + "}": v for k, v in values.items()})
    for k, v in subs.items():
        q = q.replace(k, v)
    left = re.findall(r"\{[A-Za-z_][\w:]*\}", q)
    return q, left


def walk(items):
    for it in items:
        yield it
        c = it.get("content", {})
        if isinstance(c, dict) and "items" in c:
            yield from walk(c["items"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--out")
    ap.add_argument("--table", help="run with the Table filter set to this one table (for example AbstractEventLogs_CL)")
    ap.add_argument("--workspace-resource", required=True, help="the --workspace's resource id, for the Resource Graph tiles")
    ap.add_argument("--compare-resource", action="append", default=[], help="another workspace for the Compare workspaces tiles")
    a = ap.parse_args()
    subscription = a.workspace_resource.split("/")[2]
    compare_ids = [customer_id(r) for r in a.compare_resource]
    global TABLE
    if a.table:
        TABLE = f"'{a.table}'"
    if a.table == "AbstractEventLogs_CL":
        EXPECTED_EMPTY["src-quality"] = "ASIM normalization does not apply to ACS rows kept in AbstractEventLogs_CL"
    wb = json.loads(WB.read_text())
    values = {"Workspace": a.workspace_resource, "PricePerGB": str(hub.ANALYTICS_PRICE),
              "CompareWorkspaces": ",".join(f"'{r}'" for r in [a.workspace_resource, *a.compare_resource])}
    for name, tail in PROBES.items():
        q, _ = fill(hub.BASE + "\n| " + tail, {}, a.days)      # the same filters the tiles get
        rows, err, _ = az_query(a.workspace, q, a.days)
        values[name] = (rows[0]["v"] if rows else "none-found").replace("'", "\\'")
        values[name + "Key"] = base64.b64encode((rows[0]["v"] if rows else "none-found").encode()).decode()   # as base64_encode_tostring
    results, failures = [], []
    for it in walk(wb["items"]):
        c = it.get("content", {})
        if it.get("type") == 9:
            for p in c.get("parameters", []):
                if p.get("queryType", 0) == 0 and p.get("query"):
                    q, left = fill(p["query"], values, a.days)
                    rows, err, ms = az_query(a.workspace, q, a.days)
                    results.append({"name": "param:" + p["name"], "rows": None if rows is None else len(rows), "error": err, "ms": ms})
        if it.get("type") == 10:
            rules_q = next(p["query"] for x in walk(wb["items"]) if x.get("type") == 9
                           for p in x["content"]["parameters"] if p["name"] == "Rules")
            rows, err, ms = metrics_query(it, subscription, rules_q, a.days, a.workspace_resource)
            results.append({"name": it["name"], "title": c.get("title", ""), "viz": "metrics",
                            "rows": None if rows is None else len(rows), "error": err, "ms": ms, "sample": (rows or [])[:8]})
            continue
        if it.get("type") != 3:
            continue
        q, left = fill(c["query"], values, a.days)
        if c.get("queryType") == 1:
            rows, err, ms = arg_query(subscription, q)
        elif c.get("crossComponentResources") == ["{CompareWorkspaces}"]:
            rows, err, ms = az_query(a.workspace, q, a.days, compare_ids)
        else:
            rows, err, ms = az_query(a.workspace, q, a.days)
        rec = {"name": it["name"], "title": c.get("title", ""), "viz": c.get("visualization"),
               "rows": None if rows is None else len(rows), "error": err or (f"unfilled tokens {left}" if left else None), "ms": ms,
               "sample": (rows or [])[:2]}
        results.append(rec)
    for r in results:
        if not r["error"] and not r["rows"] and r["name"] in EXPECTED_EMPTY_IF:
            q, _ = fill(EXPECTED_EMPTY_IF[r["name"]][0], values, a.days)
            rows, err, _ = az_query(a.workspace, q, a.days)
            n = int(rows[0].get("Count")) if rows and rows[0].get("Count") is not None else None   # az returns it as text
            r["probe"] = {"count": n, "error": err}
            if n == 0:
                EXPECTED_EMPTY[r["name"]] = EXPECTED_EMPTY_IF[r["name"]][1] + " (probe: 0)"
    for r in results:
        if r["error"]:
            failures.append(f"{r['name']}: ERROR {r['error']}")
            status = "ERROR " + r["error"][:120]
        elif not r["rows"]:
            if r["name"] in EXPECTED_EMPTY:
                status = f"empty, expected: {EXPECTED_EMPTY[r['name']]}"
            else:
                failures.append(f"{r['name']}: empty")
                status = "EMPTY (not allowed)"
        else:
            status = f"{r['rows']} rows"
        print(f"{r['name']:22} {r.get('viz') or '':15} {r['ms']:6} ms  {status}")
        if r["name"].startswith("cw-") and r.get("sample"):
            r["workspaces_seen"] = sorted({str(x.get("Workspace ID")) for x in r["sample"] if x.get("Workspace ID")})
    print(f"\n{len(results)} queries, {len(failures)} failures; click-through values used: {values}")
    if a.out:
        Path(a.out).write_text(json.dumps({"workspace": a.workspace, "days": a.days, "values": values, "results": results,
                                           "failures": failures}, indent=1, default=str))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
