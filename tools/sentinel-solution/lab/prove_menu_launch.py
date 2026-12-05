"""Run the one-line launch commands the guides print for the menu installers, and record each run as proof.

  python tools/sentinel-solution/lab/prove_menu_launch.py [--pwsh <path>] [--evidence <file.json>]

Each command runs exactly as printed, in an empty folder, with one replacement that is recorded beside the result: the
public repository's address (raw.githubusercontent.com) becomes a local web server that serves this checkout's files at
the same paths, because the public repository gets the menus only when the owner publishes it. The menu then starts on
its own, as a reader's Cloud Shell would, and is answered 0 (Quit). A run passes when the command exits 0 and the menu
printed its banner and its question with every item.

Writes the result into tools/sentinel_walkthrough/proof.json (the setup playbook) and tools/sentinel-discovery/proof.json
(the Discovery page), keyed by the SHA-256 of the printed command, as their other blocks are.
"""
from __future__ import annotations

import argparse
import datetime
import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
from tools.sentinel_discovery_page import blocks as dblocks  # noqa: E402
from tools.sentinel_walkthrough import blocks as wblocks, model as m  # noqa: E402

PREFIX = "/IamABS3C/abstract-cloud-templates/main/"
RAW = "https://raw.githubusercontent.com" + PREFIX


class Mirror(http.server.SimpleHTTPRequestHandler):
    """Serves this checkout at the public repository's raw paths (templates/ only)."""

    def translate_path(self, path):
        p = path.split("?", 1)[0]
        if not p.startswith(PREFIX + "templates/"):
            return str(REPO / "does-not-exist")
        return str(REPO / p[len(PREFIX):])

    def log_message(self, *a):
        pass


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def run(code: str, shell: str, base: str, pwsh: str, items: int) -> dict:
    local = code.replace(RAW, base + PREFIX)
    work = Path(tempfile.mkdtemp(prefix="menu-launch-"))
    env = dict(os.environ, NO_COLOR="1", TERM="xterm-256color")
    argv = ["bash", "-c", local] if shell == "bash" else [pwsh, "-NoProfile", "-Command", local]
    r = subprocess.run(argv, input="0\n", capture_output=True, text=True, cwd=work, env=env, timeout=300)
    out = r.stdout
    want = ["What would you like to do?"] + [f"   {i}. " for i in range(items + 1)]
    missing = [w for w in want if w not in out]
    ok = r.returncode == 0 and not missing and "Log file:" in out and "|_) " in out   # the banner and the log line
    downloaded = sorted(p.name for p in work.iterdir() if p.suffix in (".sh", ".ps1"))
    shutil.rmtree(work)
    return {"status": "passed" if ok else "failed", "exit": r.returncode, "missing": missing, "downloaded": downloaded,
            "stderr": r.stderr.strip()[-400:], "first_lines": out.splitlines()[:8]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pwsh", default=shutil.which("pwsh") or "pwsh")
    ap.add_argument("--evidence")
    a = ap.parse_args(argv)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Mirror, directory=str(REPO)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    where = f"this Mac (bash {platform_bash()}, {a.pwsh}), an empty scratch (temporary) folder per run, menu answered 0; scripts from commit {commit}"
    replaced = [["https://raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/", "a local web server serving this checkout at the same paths "
                 "(the public repository gets the menus when the owner publishes it)"]]
    results = {}
    wproof = json.loads(wblocks.PROOF.read_text())
    for meth, code in m.MENU_LAUNCH.items():
        shell = "bash" if meth == "menu-cli" else "pwsh"
        res = run(code, shell, base, a.pwsh, 9)
        key = wblocks.sha(wblocks.printed(code))
        rec = {"id": f"steps.menu-get.do.{meth}", "status": res["status"], "recorded": now(), "where": where, "replaced": replaced,
               "source": "tools/sentinel-solution/lab/prove_menu_launch.py", "errors": [] if res["status"] == "passed" else [res],
               "read_back": f"downloaded {', '.join(res['downloaded'])}; the menu showed What would you like to do? with items 0 to 9"}
        wproof["blocks"][key] = rec
        results[meth] = dict(res, key=key)
        print(meth, res["status"], res["missing"] or "", res["stderr"][-200:] if res["status"] != "passed" else "")
    wblocks.PROOF.write_text(json.dumps(wproof, indent=1, sort_keys=True) + "\n")
    dproof = dblocks.load_proof()
    for bid in ("menu-cli-launch", "menu-ps-launch"):
        b = dblocks.BLOCKS[bid]
        shell = "bash" if b["shell"] == "bash" else "pwsh"
        res = run(b["code"], shell, base, a.pwsh, 5)
        key = dblocks.sha(b["code"])
        dproof.setdefault("blocks", {})[key] = {"id": bid, "status": res["status"], "recorded": now(), "where": where, "replaced": replaced,
                                                "source": "tools/sentinel-solution/lab/prove_menu_launch.py",
                                                "errors": [] if res["status"] == "passed" else [res],
                                                "read_back": f"downloaded {', '.join(res['downloaded'])}; the menu showed What would you like to do? with items 0 to 5"}
        results[bid] = dict(res, key=key)
        print(bid, res["status"], res["missing"] or "", res["stderr"][-200:] if res["status"] != "passed" else "")
    dblocks.PROOF.write_text(json.dumps(dproof, indent=1, sort_keys=True) + "\n")
    srv.shutdown()
    if a.evidence:
        Path(a.evidence).write_text(json.dumps({"what": "The guides' one-line menu launch commands, run as printed", "recorded": now(), "commit": commit,
                                                "where": where, "replaced": replaced, "results": results}, indent=1) + "\n")
    return 0 if all(r["status"] == "passed" for r in results.values()) else 1


def platform_bash() -> str:
    return subprocess.run(["bash", "-c", "echo $BASH_VERSION"], capture_output=True, text=True).stdout.strip()


if __name__ == "__main__":
    sys.exit(main())
