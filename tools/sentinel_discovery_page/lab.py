"""Runs the Sentinel Discovery page's command blocks and records what passed in tools/sentinel-discovery/proof.json.

    python -m tools.sentinel_discovery_page.lab cli --rg <scratch-rg> --ws-rg <scratch-ws-rg> --ws <workspace>
    python -m tools.sentinel_discovery_page.lab ps --ws-rg <scratch-ws-rg> --ws <workspace> [--pwsh <path>]
    python -m tools.sentinel_discovery_page.lab cleanup --rg <scratch-rg>
    python -m tools.sentinel_discovery_page.lab note <key> <json>          # a non-block record (the form run, screenshots)

Each block runs as the page prints it, from the folder the download zip unpacks to, with the reader's placeholders
replaced by scratch values; every replacement is recorded beside the result. A block passes when every command in it
exited 0. Scratch resource groups only. One addition is recorded as a replacement, never hidden: the deploy runs with
assignSubscriptionReader=false, because Reader on the subscription is a write outside the scratch groups.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from tools.sentinel_discovery_page import files as F
from tools.sentinel_discovery_page.blocks import BLOCKS, DEPLOYMENT, FOLDER, PROOF, load_proof, sha

REPO = F.REPO
WORK = REPO / ".manual-lab/discovery-lab"
LOCATION = "eastus"
SUB = os.environ.get("ABSTRACT_LAB_SUBSCRIPTION") or subprocess.run(
    ["az", "account", "show", "--query", "id", "-o", "tsv"], capture_output=True, text=True).stdout.strip()


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def unpack(dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with zipfile.ZipFile(F.OUT / "files" / F.ZIP) as zf:
        zf.extractall(dest)
    for p in (dest / FOLDER).glob("*.sh"):
        p.chmod(0o755)
    return dest


def run_block(bid: str, subs: list[tuple[str, str]], cwd: Path, where: str, note: str = "") -> dict:
    code = BLOCKS[bid]["code"]
    text = code
    for old, new in subs:
        assert old in text, (bid, old)
        text = text.replace(old, new)
    script = "set -e\n" + text + "\n"
    t0 = datetime.datetime.now(datetime.timezone.utc)
    p = subprocess.run(["bash", "-c", script], cwd=cwd, capture_output=True, text=True, env={**os.environ, "LAB_SUB": SUB})
    secs = int((datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    log = WORK / "logs" / f"{bid}-{t0.strftime('%H%M%S')}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(f"$ {text}\n--- exit {p.returncode}\n--- stdout\n{p.stdout}\n--- stderr\n{p.stderr}")
    rec = {"id": bid, "status": "passed" if p.returncode == 0 else "failed", "exit": p.returncode, "seconds": secs,
           "recorded": now(), "replaced": [list(x) for x in subs], "where": where, "log": str(log.relative_to(REPO))}
    if note:
        rec["note"] = note
    if p.returncode:
        rec["errors"] = p.stderr.strip().splitlines()[-5:]
    save_block(code, rec)
    print(json.dumps(rec, indent=1))
    return {"rec": rec, "stdout": p.stdout, "stderr": p.stderr}


def save_block(code: str, rec: dict) -> None:
    proof = load_proof()
    proof.setdefault("blocks", {})[sha(code)] = rec
    PROOF.write_text(json.dumps(proof, indent=1, sort_keys=True) + "\n")


def save_note(key: str, value) -> None:
    proof = load_proof()
    proof.setdefault("runs", {})[key] = value
    PROOF.write_text(json.dumps(proof, indent=1, sort_keys=True) + "\n")


def cli(a) -> None:
    root = unpack(WORK / a.rg)
    folder = root / FOLDER
    where = f"scratch resource group {a.rg}, reading scratch workspace {a.ws} in scratch resource group {a.ws_rg}; both deleted after the run"
    rg = [("<discovery-resource-group>", a.rg)]
    r = run_block("cli-signin", [("az login\n", "# az login (already signed in)\n"), ("<subscription-id>", "\"$LAB_SUB\"")], root, where)
    r = run_block("cli-deploy", rg + [("<region>", LOCATION), ("<workspace-name>", a.ws),
                                      ("workspaceResourceGroup=<workspace-resource-group>",
                                       f"workspaceResourceGroup={a.ws_rg} assignSubscriptionReader=false")], root, where,
                  note="assignSubscriptionReader=false added: Reader on the subscription is a write outside the scratch groups. "
                       "With it off the kit records the subscription-wide areas as not read.")
    run_block("outputs", rg, folder, where)
    run_block("download", rg, folder, where)
    for f in ("report.html", "inventory.zip"):
        p = folder / f
        print(f, p.is_file() and p.stat().st_size)
    out = json.loads(subprocess.run(["az", "deployment", "group", "show", "-g", a.rg, "-n", DEPLOYMENT, "--query", "properties.outputs", "-o", "json"],
                                    capture_output=True, text=True).stdout or "{}")
    vals = {k: v.get("value") for k, v in out.items()}
    for k in ("identityPrincipalId", "reportBlobUrl", "workbookId"):   # lab ids stay in the log, not in the committed record
        vals[k] = "present" if vals.get(k) else vals.get(k)
    save_note("azure-cli", {"recorded": now(), "where": where, "outputs": vals,
                            "downloaded": {f: (folder / f).stat().st_size for f in ("report.html", "inventory.zip") if (folder / f).is_file()}})


def ps(a) -> None:
    root = unpack(WORK / "ps")
    folder = root / FOLDER
    where = f"local PowerShell {a.pwsh_version} on macOS with the Azure CLI signed in, reading scratch workspace {a.ws} in scratch resource group {a.ws_rg}; deleted after the run"
    subs = [("./Get-SentinelInventory.ps1", f"{a.pwsh} -NoProfile -File ./Get-SentinelInventory.ps1"),
            ("<subscription-id>", "\"$LAB_SUB\""), ("<workspace-resource-group>", a.ws_rg), ("<workspace-name>", a.ws)]
    r = run_block("ps-run", subs, folder, where,
                  note="Run with pwsh -NoProfile -File, the same script and arguments; Cloud Shell runs the line as printed.")
    zips = sorted(folder.glob("*.zip"))
    summ = {}
    for z in zips:
        if z.name == F.ZIP:
            continue
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            sj = [n for n in names if n.endswith("summary.json")]
            if sj:
                s = json.loads(zf.read(sj[0]))
                summ = {k: s.get(k) for k in ("kitVersion", "areasOk", "areasTotal", "readErrors", "readsRefused", "azureCalls") if k in s}
            summ["files"] = len(names)
    save_note("powershell", {"recorded": now(), "where": where, "exit": r["rec"]["exit"], "zip": summ,
                             "console_tail": [ln for ln in r["stdout"].splitlines()[-8:] if SUB not in ln]})


def cleanup(a) -> None:
    root = WORK / a.rg
    folder = root / FOLDER
    if not folder.is_dir():
        unpack(root)
    where = f"scratch resource group {a.rg}"
    rg = [("<discovery-resource-group>", a.rg)]
    run_block("cleanup-preview", rg, folder, where, note=a.note)
    if not a.preview_only:
        run_block("cleanup", rg, folder, where)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("cli"); c.add_argument("--rg", required=True); c.add_argument("--ws-rg", required=True); c.add_argument("--ws", required=True)
    p = sp.add_parser("ps"); p.add_argument("--ws-rg", required=True); p.add_argument("--ws", required=True)
    p.add_argument("--pwsh", default="/usr/local/microsoft/powershell/7/pwsh")
    d = sp.add_parser("cleanup"); d.add_argument("--rg", required=True)
    d.add_argument("--preview-only", action="store_true"); d.add_argument("--note", default="")
    n = sp.add_parser("note"); n.add_argument("key"); n.add_argument("value")
    a = ap.parse_args(argv)
    if a.cmd == "cli":
        cli(a)
    elif a.cmd == "ps":
        a.pwsh_version = subprocess.run([a.pwsh, "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"], capture_output=True, text=True).stdout.strip()
        ps(a)
    elif a.cmd == "cleanup":
        cleanup(a)
    else:
        save_note(a.key, json.loads(a.value))
    return 0


if __name__ == "__main__":
    sys.exit(main())
