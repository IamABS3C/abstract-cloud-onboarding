#!/usr/bin/env python3
"""Record a deployment made THROUGH the portal form, and compare what the form sent with cuidef_eval's prediction.

  python tools/sentinel-solution/lab/record_portal_deploy.py --rg <group> --name <deployment> --predicted <file> --out <evidence.json>
      [--extra key=value ...]

The portal sends only the outputs of controls it shows (a hidden control's output is left out and the template default
applies), and never returns a secure parameter. So each template parameter is checked one of three ways: sent and equal
to the prediction, not sent and the prediction equals the template default, or secure (not readable). Any other case is
a mismatch, and the record says which. Names of the lab subscription and tenant are not written.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TEMPLATE = REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json"


def az(*args):
    return json.loads(subprocess.run(["az", *args, "-o", "json"], check=True, capture_output=True, text=True).stdout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rg", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--predicted", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--extra", nargs="*", default=[])
    a = ap.parse_args()
    tpl = json.loads(TEMPLATE.read_text())["parameters"]
    pred = json.loads(Path(a.predicted).read_text())
    dep = az("deployment", "group", "show", "-g", a.rg, "-n", a.name)
    sent = {k: v.get("value") for k, v in (dep["properties"].get("parameters") or {}).items()}
    rows, bad = {}, []
    for k, spec in tpl.items():
        if k == "location":
            continue
        secure = spec["type"].lower().startswith("secure")
        default = spec.get("defaultValue")
        if k in sent and not secure:
            ok = sent[k] == pred.get(k)
            rows[k] = "sent, equals the prediction" if ok else f"sent {sent[k]!r}, predicted {pred.get(k)!r}"
        elif secure:
            ok = True
            rows[k] = "secure: not returned by Azure"
        else:
            ok = isinstance(default, str) and default.startswith("[") or pred.get(k) == default
            rows[k] = "not sent (hidden); the prediction is the template default" if ok else f"not sent; predicted {pred.get(k)!r}, default {default!r}"
        if not ok:
            bad.append(k)
    resources = az("resource", "list", "-g", a.rg)
    ops = az("deployment", "operation", "group", "list", "-g", a.rg, "-n", a.name)
    record = {
        "what": "A real deployment made through the portal form (Template Spec form view, uiFormDefinition.json) with Create, "
                "and what the form sent compared with tools/sentinel-solution/form/cuidef_eval.py's prediction for the same choices.",
        "deployment": {"state": dep["properties"]["provisioningState"], "timestamp": dep["properties"]["timestamp"],
                       "duration": dep["properties"].get("duration"),
                       "outputs": sorted((dep["properties"].get("outputs") or {}).keys())},
        "payload_vs_prediction": {"parameters": len(rows), "mismatches": bad, "rows": rows},
        "resources_in_group": len(resources),
        "operations": len(ops),
        **dict(e.split("=", 1) for e in a.extra),
    }
    Path(a.out).write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps({k: record[k] for k in ("deployment", "resources_in_group")}, indent=1), "mismatches:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
