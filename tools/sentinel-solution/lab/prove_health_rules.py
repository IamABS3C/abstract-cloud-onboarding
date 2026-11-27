"""Run the health rules' KQL against a real lab workspace at pinned times, and write the result as evidence.

Each case pins the rule's `_now` to a moment in the workspace's real history, so the positive controls are real silences and
real first appearances, never fabricated rows. The query is assembled the way build_content.py assembles it (the shared
AbstractRows prefix plus the rule), with the deployment's vendor-table list filled in. Read-only: it only runs queries.

  python tools/sentinel-solution/lab/prove_health_rules.py --workspace <customerId> --native okta,csl-cef,... \
      --case data-stopped=2026-11-23T14:45:00Z:positive --case data-stopped=now:any ... --out evidence/NN-health-rules.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
RULES = REPO / "templates" / "azure" / "azure-destination-sentinel-solution" / "content" / "rules"
PREFIXED = {"data-stopped": "data-stopped-arriving.kql", "new-source": "new-source-seen.kql",
            "table-only": "../hunting/sources-only-in-abstract-table.kql"}
PLAIN = {"ingestion-errors": "ingestion-errors.kql"}


def rule_query(key: str, native: list[str]) -> str:
    """The rule's KQL as the solution deploys it: prefix (for the AbstractRows rules) + rule, vendor list filled in."""
    if key in PREFIXED:
        q = (RULES / "_abstract-rows.kql").read_text() + "\n" + (RULES / PREFIXED[key]).read_text()
    else:
        q = (RULES / PLAIN[key]).read_text()
    return q.replace("__ABSTRACT_NATIVE_VENDORS__", json.dumps(native))


def pin(query: str, at: str) -> str:
    if at == "now":
        return query
    assert "let _now = now();" in query, "every health rule pins its clock through `let _now = now();`"
    return query.replace("let _now = now();", f"let _now = datetime({at});")


def run(workspace: str, query: str) -> tuple[int, list[dict], str]:
    p = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", workspace, "--analytics-query", query, "-o", "json"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        return p.returncode, [], (p.stderr or p.stdout)[-800:]
    rows = json.loads(p.stdout or "[]")
    return 0, [{k: v for k, v in r.items() if k != "TableName"} for r in rows], ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", required=True, help="Log Analytics workspace customerId")
    ap.add_argument("--native", default="", help="the deployment's nativeVendors, comma separated")
    ap.add_argument("--case", action="append", required=True,
                    help="rule=TIME:expect, TIME an ISO instant or now, expect positive (rows), negative (no rows) or any")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    native = [v for v in a.native.split(",") if v]
    results, failed = [], 0
    for case in a.case:
        key, rest = case.split("=", 1)
        at, expect = rest.rsplit(":", 1)
        code, rows, err = run(a.workspace, pin(rule_query(key, native), at))
        ok = code == 0 and (expect == "any" or (expect == "positive") == bool(rows))
        failed += not ok
        results.append({"rule": key, "pinned_now": at, "expect": expect, "ok": ok, "rows": len(rows),
                        "sample": rows[:8], "error": err})
        print(f"{'PASS' if ok else 'FAIL'} {key} at {at}: {len(rows)} row(s), expected {expect}" + (f" ERROR {err[:200]}" if err else ""))
    Path(a.out).write_text(json.dumps({"workspace_customer_id_prefix": a.workspace[:8], "native": native,
                                       "cases": results}, indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
