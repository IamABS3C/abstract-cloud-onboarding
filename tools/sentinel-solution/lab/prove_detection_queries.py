#!/usr/bin/env python3
"""Lab only, read-only: run each Defender custom detection's query in a Log Analytics workspace.

    python3 lab/prove_detection_queries.py <scratch group for the what-if> <workspace customer id> <vendor,vendor> <out.json>

The query is the one Azure Resource Manager builds: the what-if of the piece, one detection at a time, gives the finished
text (a what-if creates nothing). Each query runs as it is, which also gives its columns, and once more with its one-hour window
widened to 30 days, so that there are rows to look at. It proves the KQL in Log Analytics. It does not prove that Defender
accepts the detection."""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PIECE = Path(__file__).resolve().parents[3] / "templates/azure/_pieces/azure-destination-sentinel-solution/defender-detections/azuredeploy.json"


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    return (json.loads(r.stdout) if r.returncode == 0 else None), r.stderr.strip()


def main():
    group, ws, vendors, out = sys.argv[1], sys.argv[2], sys.argv[3].split(","), sys.argv[4]
    t, rows = json.loads(PIECE.read_text()), []
    with tempfile.TemporaryDirectory() as d:
        params = Path(d) / "p.json"
        params.write_text(json.dumps({"parameters": {k: {"value": vendors} for k in t["parameters"]}}))
        for r in t["resources"]:
            f = Path(d) / "one.json"
            f.write_text(json.dumps({**t, "resources": [r]}))
            w, err = az("deployment", "group", "what-if", "-g", group, "-f", str(f), "-p", f"@{params}", "--no-pretty-print")
            assert w, err
            p = w["potentialChanges"][0]["after"]["Properties"]
            q, a = p["queryCondition"]["queryText"], p["detectionAction"]["alertTemplate"]
            need = {"TimeGenerated"} | set(a["customDetails"].values()) | set(re.findall(r"\{\{(\w+)\}\}", a["title"] + a["description"]))
            need |= {v for maps in a["entityMappings"].values() for m in maps for k, v in m.items() if k.endswith("Column")}
            row = {"detection": p["displayName"], "id": p["id"], "statusInTemplate": p["status"], "placeholderLeft": "__ABSTRACT" in q}
            schema, err = az("monitor", "log-analytics", "query", "-w", ws, "--analytics-query", q + "\n| getschema | project ColumnName, ColumnType")
            row["parses"], row["error"] = schema is not None, err[:400] if schema is None else ""
            cols = {c["ColumnName"]: c["ColumnType"] for c in schema or []}
            row["missingColumns"], row["timeGeneratedType"] = sorted(need - set(cols)), cols.get("TimeGenerated")
            wide = q.replace("let lookback = 1h;", "let lookback = 30d;")
            row["windowWidened"] = wide != q
            for name, text in (("rowsAsIs", q), ("rowsIn30Days", wide)):
                n, err = az("monitor", "log-analytics", "query", "-w", ws, "--analytics-query", text + "\n| count")
                row[name] = int(n[0]["Count"]) if n else err[:200]
            rows.append(row)
            print(json.dumps(row))
    Path(out).write_text(json.dumps({"workspace": ws, "vendors": vendors, "results": rows}, indent=1) + "\n")
    return 0 if all(r["parses"] and not r["missingColumns"] and not r["placeholderLeft"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
