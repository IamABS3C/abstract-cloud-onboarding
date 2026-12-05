"""Validate every Deploy to Azure piece template against a scratch resource group, and record the result.

  python tools/sentinel-solution/lab/validate_pieces.py --resource-group <scratch-rg> --workspace <ws> --out <evidence.json>

Runs `az deployment group validate` for each piece in pieces/catalog.json (and the Discovery catalog) with the values the
form would send: the workspace's name and region, and placeholder values for the Abstract destination's inputs (validate
sends nothing to Abstract). Scratch resource groups only: validate changes nothing, but the group must hold the workspace.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
AZURE = REPO / "templates/azure"
CATALOGS = [AZURE / "_pieces/azure-destination-sentinel-solution/catalog.json", AZURE / "_pieces/azure-destination-sentinel-discovery/catalog.json"]
PLACEHOLDERS = {"destinationName": "sentinel-validate-only", "abstractVendorAccountId": "ValidateOnly", "abstractClientId": "00000000-0000-0000-0000-0000000000a1",
                "apiKeyVaultName": "abs-validate-kv"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--resource-group", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    region = subprocess.run(["az", "resource", "show", "-g", a.resource_group, "-n", a.workspace, "--resource-type",
                             "Microsoft.OperationalInsights/workspaces", "--query", "location", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
    if not region:
        print(f"no workspace {a.workspace} in {a.resource_group}", file=sys.stderr)
        return 2
    seen, results = set(), []
    for cat in CATALOGS:
        for p in json.loads(cat.read_text())["pieces"]:
            if p["template"] in seen:
                continue
            seen.add(p["template"])
            t = json.loads((AZURE / p["template"]).read_text())
            params = {}
            for name, spec in t["parameters"].items():
                if name in ("workspace", "workspaceName"):
                    params[name] = a.workspace
                elif name in ("location", "workspaceLocation"):
                    params[name] = region
                elif name in PLACEHOLDERS:
                    params[name] = PLACEHOLDERS[name]
            args = ["az", "deployment", "group", "validate", "-g", a.resource_group, "-n", f"validate-{p['id']}"[:64],
                    "--template-file", str(AZURE / p["template"]), "--parameters", *[f"{k}={v}" for k, v in params.items()],
                    "--query", "properties.provisioningState", "-o", "tsv"]
            r = subprocess.run(args, capture_output=True, text=True)
            err = (r.stderr.strip().splitlines() or [""])[-1][:400] if r.returncode else ""
            results.append({"piece": p["id"], "template": p["template"], "parameters": params,
                            "state": r.stdout.strip() if r.returncode == 0 else "failed", "error": err})
            print(f"{p['id']:<40} {results[-1]['state']} {err[:160]}")
    ok = sum(1 for x in results if x["state"] == "Succeeded")
    out = {"what": "az deployment group validate on every Deploy to Azure piece template", "recorded": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
           "resource_group": a.resource_group, "workspace": a.workspace, "region": region,
           "commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
           "validated": ok, "templates": len(results), "results": results}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"{ok} of {len(results)} templates validated")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
