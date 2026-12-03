"""Runs the walkthrough's Azure CLI blocks and verification queries, and records what passed in proof.json.

    python -m tools.sentinel_walkthrough.lab script manual|template --rg <scratch-rg>   # writes the session script
    python -m tools.sentinel_walkthrough.lab record <log> [<log> ...]                   # log(s) -> proof.json
    python -m tools.sentinel_walkthrough.lab queries --workspace <customer-id>          # read-only queries -> proof.json

Each block is the text the page prints (blocks.printed), with the reader's placeholders replaced by lab values; the
replacements are recorded beside the result. A block passes when every command in it exited 0. Scratch resource
groups only: the session script never touches another group, and the caller deletes the group afterwards.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from tools.sentinel_walkthrough import blocks, model as m

REPO = m.REPO
WORK = REPO / ".manual-lab/walkthrough-lab"
SUB = os.environ.get("ABSTRACT_LAB_SUBSCRIPTION") or subprocess.run(["az", "account", "show", "--query", "id", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
LOCATION = "eastus"

MANUAL_ORDER = ["before", "workspace", "dce", "table", "vendor-tables", "lake-table", "rule-main", "rule-family", "rule-errors",
                "content-hunting", "content-discovery-workbook", "content-connector", "keyvault", "discovery"]


def _model() -> dict:
    return json.loads((m.OUT / "walkthrough.json").read_text())


def _block(model, sid, meth):
    for b in blocks.code_blocks(model):
        if b["step"] == sid and b["method"] == meth:
            return b
    raise KeyError((sid, meth))


def _wrap(b: dict, subs: list[tuple[str, str]]) -> str:
    code = b["code"]
    for old, new in subs:
        code = code.replace(old, new)
    return f'\nCUR="{b["key"]}"; echo "@@BEGIN $CUR {b["id"]}"\n{code}\necho "@@END $CUR"\nCUR=glue\n'


HEAD = """#!/usr/bin/env bash
set -E
CUR=glue
trap 'echo "@@ERR $CUR line $LINENO: exit $? in: ${BASH_COMMAND:0:160}"' ERR
cd "$(dirname "$0")"
"""


def manual_script(rg: str, only: tuple[str, ...] = ()) -> tuple[str, list]:
    model = _model()
    tag = re.sub(r"[^a-z0-9]", "", rg)[-10:]
    dl = WORK / rg / "abstract-manual"
    if dl.exists():
        shutil.rmtree(dl)
    shutil.copytree(m.OUT / "files", dl)
    # the files the page offers for one vendor: Check Point's rule and filled content, and the Windows family rule
    asm = m.OUT / "files/assembled"
    shutil.copytree(asm / "csl-cef", dl, dirs_exist_ok=True)
    shutil.copytree(asm / "windows-securityevent" / "rules", dl / "rules", dirs_exist_ok=True)
    for extra in (dl / "rules").glob("*.json"):   # rules/family holds only the family rule files
        pass
    subs = [("az login ", "# az login "), ("SUB=<subscription-id>", f"SUB={SUB}"), ("RG=<resource-group>", f"RG={rg}"),
            ("LOCATION=<region>", f"LOCATION={LOCATION}"), ("WS=<workspace-name>", f"WS=abs-pb-ws-{tag}"),
            ("KV=<key-vault-name>", f"KV=abspb{tag}"), ("KV=<vault-name>", f"KV=abspb{tag}"),
            ("SA=<storage-account-name>", f"SA=abspb{tag}")]
    out = [HEAD]
    for sid in (["before", *only] if only else MANUAL_ORDER):
        if sid == "rule-main":   # Microsoft Sentinel creates CommonSecurityLog a minute or two after it is switched on
            out.append('for i in $(seq 1 30); do az monitor log-analytics workspace table show -g "$RG" --workspace-name "$WS" -n CommonSecurityLog -o none 2>/dev/null && break; sleep 20; done 2>/dev/null\n'
                       'for i in $(seq 1 30); do az monitor log-analytics workspace table show -g "$RG" --workspace-name "$WS" -n SecurityEvent -o none 2>/dev/null && break; sleep 20; done 2>/dev/null\n')
        out.append(_wrap(_block(model, sid, "manual-cli"), subs))
    return "".join(out), subs


def template_script(rg: str, only: tuple[str, ...] = ()) -> tuple[str, list]:
    model = _model()
    work = WORK / rg
    # the clone the Bicep route works in: the repository's template folder as it will be published
    clone = work / "abstract-cloud-templates/templates/azure"
    if clone.exists():
        shutil.rmtree(clone)
    # the whole templates/azure folder: main.bicep refers to sibling templates and to _modules
    shutil.copytree(m.SOLUTION.parent, clone, ignore=shutil.ignore_patterns(".terraform", "*.tfstate*", "terraform"))
    a = m.default_answers()
    a.update(method="template-cli", sources=["csl-cef", m.CATCH_ALL])
    a["options"].update(appMode="CreateWithScript", installContentHub=True)
    params = m.params_file(a)
    params["parameters"]["appManagedIdentityResourceId"]["value"] = (
        f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-app-creator")
    params["parameters"]["appDisplayName"] = {"value": f"abstract-playbook-proof-{rg[-6:]}"}
    params["parameters"]["tags"] = {"value": {"purpose": "abstract-playbook-proof"}}
    sol = clone / m.SOLUTION.name
    (sol / blocks.PARAMS_NEW).write_text(json.dumps(params, indent=2))
    subs = [("az login ", "# az login "), ("SUB=<subscription-id>", f"SUB={SUB}"), ("RG=<resource-group>", f"RG={rg}"),
            ("LOCATION=<region>", f"LOCATION={LOCATION}"), ("WS=<workspace-name>", "WS=unused"), ("KV=<key-vault-name>", "KV=unused"),
            ("<resource-group>", rg), ('az account set --subscription "<subscription-name-or-id>"', f'az account set --subscription "{SUB}"')]
    out = [HEAD]
    out.append(_wrap(_block(model, "before", "template-cli"), subs))
    if only:   # a second session on a group that already holds the first deployment
        for sid, meth in (x.split(":") for x in only):
            out.append(_wrap(_block(model, sid, meth), subs))
        out.append('echo "@@STATE rerun $(az deployment group show -g "$RG" -n azure-destination-sentinel-solution --query properties.provisioningState -o tsv)"\n')
        return "".join(out), subs
    out.append('az group create -n "$RG" -l "$LOCATION" --tags purpose=abstract-playbook-proof -o none\n')
    out.append(_wrap(_block(model, "app", "template"), subs))
    out.append("sleep 90\n")
    # the Bicep route: what-if, then the deployment (from the clone folder, as the block's cd says)
    bicep = _block(model, "template-deploy", "bicep")
    out.append(_wrap(bicep, subs))
    # a new workspace can stop once with InvalidOutputTable; the guide says to deploy again with the same inputs
    out.append('ST=$(az deployment group show -g "$RG" -n azure-destination-sentinel-solution --query properties.provisioningState -o tsv)\n'
               'echo "@@STATE first-deploy $ST"\n'
               'if [ "$ST" != Succeeded ]; then az deployment operation group list -g "$RG" -n azure-destination-sentinel-solution '
               '--query "[?properties.provisioningState==\'Failed\'].properties.statusMessage.error.message" -o tsv | head -c 600; sleep 180; fi\n')
    out.append(_wrap(_block(model, "template-preview", "template-cli"), subs))
    out.append(_wrap(_block(model, "template-deploy", "template-cli"), subs))
    out.append('echo "@@STATE second-deploy $(az deployment group show -g "$RG" -n azure-destination-sentinel-solution --query properties.provisioningState -o tsv)"\n')
    out.append(_wrap(_block(model, "template-outputs", "template-cli"), subs + [("<abstract-app-object-id>", '$(az deployment group show -g "$RG" -n azure-destination-sentinel-solution --query properties.outputs.abstractAppPrincipalId.value -o tsv)')]))
    out.append('az deployment group show -g "$RG" -n azure-destination-sentinel-solution --query "properties.outputs.{hub:contentHubSolutions.value[].{id:contentId,status:status},skipped:contentHubSkippedLanes.value,flows:dataFlowCount.value,rbac:rbacAssigned.value,secretUri:abstractClientSecretUri.value}" -o json\n')
    return "".join(out), subs


def write_script(kind: str, rg: str, only: tuple[str, ...] = (), name: str = "session") -> Path:
    assert rg.startswith("abs-pb-"), "scratch resource groups only"
    (WORK / rg).mkdir(parents=True, exist_ok=True)
    text, subs = manual_script(rg, only) if kind == "manual" else template_script(rg, only)
    if kind == "template":   # the session runs inside the clone folder after the block's cd; keep one shell
        text = text.replace('cd "$(dirname "$0")"\n', f'cd "{WORK / rg}"\n')
    p = WORK / rg / f"{name}.sh"
    p.write_text(text)
    (WORK / rg / "subs.json").write_text(json.dumps({"kind": kind, "rg": rg, "subs": subs}, indent=1))
    return p


def record(logs: list[Path]) -> dict:
    proof = blocks.load_proof()
    ids = {b["key"]: b for b in blocks.code_blocks(_model())}
    for log in logs:
        meta = json.loads((log.parent / "subs.json").read_text())
        text = log.read_text(errors="replace")
        for mt in re.finditer(r"@@BEGIN (\w+) (\S+)\n(.*?)(@@END \1|\Z)", text, re.S):
            key, bid, body, end = mt.groups()
            errs = re.findall(rf"@@ERR {key} (.*)", body)
            status = "passed" if end.startswith("@@END") and not errs else "failed"
            if key not in ids:
                continue
            prev = proof["blocks"].get(key, {})
            if prev.get("status") == "passed" and status != "passed":
                continue
            proof["blocks"][key] = {
                "id": bid, "also": sorted(b["id"] for b in blocks.code_blocks(_model()) if b["key"] == key and b["id"] != bid),
                "status": status, "errors": errs[:5], "where": f"scratch resource group {meta['rg']} ({meta['kind']} session), deleted after the run",
                "replaced": [[a, b.replace(SUB, "<lab-subscription>")] for a, b in meta["subs"] if a in ids[key]["code"]],
                "recorded": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}
        for st in re.findall(r"@@STATE (.*)", text):
            proof.setdefault("notes", [])
            note = f"{meta['rg']}: {st}"
            if note not in proof["notes"]:
                proof["notes"].append(note)
    blocks.PROOF.write_text(json.dumps(proof, indent=1, sort_keys=True) + "\n")
    return proof


def run_queries(workspace: str) -> dict:
    """Read-only: each verification query, with the lane list filled with every lane name, on a workspace that holds data."""
    proof = blocks.load_proof()
    model = _model()
    lanes = [lane for c in model["questions"][1]["choices"] for lane in c.get("lanes", [])]
    for q in blocks.queries(model):
        kql = q["kql"].replace(m.NATIVE_TOKEN, json.dumps(lanes, separators=(",", ":")))
        r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", workspace, "--analytics-query", kql, "-t", "P1D", "-o", "json"],
                           capture_output=True, text=True)
        rows = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
        ok = r.returncode == 0 and (q["expect"] != "rows" or bool(rows))
        empty_cols = sorted({k for row in rows or [] for k in row} - {k for row in rows or [] for k, v in row.items() if v not in ("", None)})
        proof["queries"][q["key"]] = {
            "id": q["id"], "status": "passed" if ok and not empty_cols else "failed", "exit": r.returncode,
            "rows": len(rows or []), "types": sorted({row.get("Type", "") for row in rows or []} - {""}), "empty_columns": empty_cols,
            "where": "the standing lab workspace, read only", "filled": {m.NATIVE_TOKEN: "every lane name"} if m.NATIVE_TOKEN in q["kql"] else {},
            "recorded": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}
    blocks.PROOF.write_text(json.dumps(proof, indent=1, sort_keys=True) + "\n")
    return proof


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("script"); s.add_argument("kind", choices=["manual", "template"]); s.add_argument("--rg", required=True)
    s.add_argument("--only", nargs="*", default=[]); s.add_argument("--name", default="session")
    r = sub.add_parser("record"); r.add_argument("logs", nargs="+", type=Path)
    q = sub.add_parser("queries"); q.add_argument("--workspace", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "script":
        print(write_script(a.kind, a.rg, tuple(a.only), a.name))
    elif a.cmd == "record":
        p = record(a.logs)
        print({k: sum(1 for v in p["blocks"].values() if v["status"] == k) for k in ("passed", "failed")})
    else:
        p = run_queries(a.workspace)
        print({k: sum(1 for v in p["queries"].values() if v["status"] == k) for k in ("passed", "failed")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
