#!/usr/bin/env python3
"""Send the Deploy to Azure form's combination matrix to `az deployment group validate` and record the result.

  python tools/sentinel-solution/lab/validate_form_matrix.py --rg <scratch resource group> [--out evidence.json]

For each combination of form/form_matrix.py it computes what the form sends (cuidef_eval) and whether the form lets it
through; then validates every combination against the compiled template in the scratch resource group, the blocked ones
too, so the record shows what the template would have done with them. Validate creates nothing. Secrets are the
placeholder FAKE-PLACEHOLDER-NOT-A-SECRET. The rule the record checks: every combination the form lets through passes
validate. A combination the form blocks may pass validate when its failure only comes at deploy time (another region,
a table on another plan, a missing role); those are marked deploy_time.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TEMPLATE = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
# Combinations the form blocks although validate accepts them, and why validate cannot show the failure.
WHY_BLOCKED = {
    "d12-asim-schemas-empty": "the template accepts an empty list; the form asks for at least one schema",
    "d13-lake-no-categories": "the template accepts it and silently creates no lake route (audit what-if: same 6 resources as lake off)",
    "d14-dest-policy-vault": "deploy time: the destination script's Key Vault Secrets User grant does nothing on an access-policy vault",
    "d15-dest-secret-uri-other-rg": "deploy time: the template grants its script identity a role on a secret in this resource group only",
    "d17-lake-wrong-plan": "deploy time: an existing table's plan cannot be changed to Auxiliary; validate has no table",
    "d18-dcr-other-region": "deploy time: Azure refuses a rule outside the workspace's region; validate has no workspace",
    "d19-automation-role-missing": "deploy time: the automation rules need the Sentinel app's role on the resource group",
}


def validate(rg: str, name: str, params: Path) -> dict:
    p = subprocess.run(["az", "deployment", "group", "validate", "-g", rg, "-n", f"m-{name[:40]}", "--template-file",
                        str(TEMPLATE), "--parameters", f"@{params}", "-o", "json"], capture_output=True, text=True)
    msg = ""
    if p.returncode:
        text = p.stderr + p.stdout
        # The template's own fail() text, or the first error message.
        for key in ("needs:", "nativeVendors", "must be", "would have", "The template", "message"):
            i = text.find(key)
            if i >= 0:
                msg = text[max(0, i - 40): i + 260].replace("\n", " ")
                break
        msg = msg or text[-300:]
    return {"validate": "pass" if p.returncode == 0 else "refused", "message": msg}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rg", required=True)
    ap.add_argument("--out", default=str(REPO / "tools/sentinel-solution/lab/evidence/208-form-matrix.json"))
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([sys.executable, str(REPO / "tools/sentinel-solution/form/form_matrix.py"), "--params", d], check=True)
        index = json.loads((Path(d) / "index.json").read_text())
        with cf.ThreadPoolExecutor(8) as ex:
            futs = {n: ex.submit(validate, a.rg, n, Path(d) / f"{n}.json") for n in index}
            res = {n: {**index[n], **f.result()} for n, f in futs.items()}
    let_through = {n: r for n, r in res.items() if not r["form_blocks"]}
    bad = sorted(n for n, r in let_through.items() if r["validate"] != "pass")
    for n, r in res.items():
        r["form"] = "blocked" if r["form_blocks"] else "let through"
        if n in WHY_BLOCKED:
            r["why_form_blocks_although_validate_passes"] = WHY_BLOCKED[n]
    record = {
        "what": "The Deploy to Azure form's combination matrix (2026-12-03 audit, 54 combinations plus the probes added with the "
                "fixes) sent to az deployment group validate. Each combination's parameters are what the fixed form sends for "
                "those choices, computed with tools/sentinel-solution/form/cuidef_eval.py; form_blocks lists why the form "
                "keeps Create disabled.",
        "recorded": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "where": f"scratch resource group {a.rg} in the lab subscription; validate creates nothing; deleted after the run",
        "template": "templates/azure/azure-destination-sentinel-solution/azuredeploy.json at the commit that adds this file",
        "rule": "every combination the form lets through passes validate",
        "totals": {"combinations": len(res), "let_through": len(let_through),
                   "let_through_and_passed": len(let_through) - len(bad), "let_through_and_refused": bad,
                   "blocked_by_form": len(res) - len(let_through),
                   "blocked_and_refused_by_template": sorted(n for n, r in res.items() if r["form_blocks"] and r["validate"] != "pass"),
                   "blocked_although_validate_passes": sorted(n for n, r in res.items() if r["form_blocks"] and r["validate"] == "pass")},
        "results": res,
    }
    Path(a.out).write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps(record["totals"], indent=1))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
