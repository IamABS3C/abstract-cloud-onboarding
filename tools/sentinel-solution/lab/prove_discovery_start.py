"""Run the Discovery page's two one-line starts of abstract-sentinel (Bash and PowerShell, both `--start discovery`) as
printed, and record each run in tools/sentinel-discovery/proof.json.

  python tools/sentinel-solution/lab/prove_discovery_start.py [--files <checkout>] [--pwsh <path>]

Same method as prove_menu_launch.py: a fresh empty HOME per run, the destinations repository's address replaced by a local
web server, and the menu answered Q (Quit) in a terminal (script(1)): the installer reads its answers from one. --files serves the installer from another checkout (for example a worktree of
the branch that adds --start), and the record names that checkout's commit. A run passes when the command exits 0 and the
tool opened on its Discovery section (its heading and items) and printed its report line.
"""
from __future__ import annotations

import argparse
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
import prove_menu_launch as plm  # noqa: E402

from tools.sentinel_discovery_page import blocks as dblocks  # noqa: E402

WANT = ["9. Discovery", "Run the inventory here", "Run the inventory inside Azure", "Q Quit"]


def run(code: str, shell: str, base: str, pwsh: str) -> dict:
    """prove_menu_launch.run, in a terminal: the installer reads its answers from a terminal, so the command runs under
    script(1), which gives it one, and Q (Quit) is typed into it. A run that does not end in five minutes fails."""
    local = code.replace(plm.RAW, base + plm.PREFIX)
    work = Path(tempfile.mkdtemp(prefix="discovery-start-"))
    env = dict(os.environ, NO_COLOR="1", TERM="xterm-256color", HOME=str(work), ABSTRACT_SENTINEL_BASE=base + plm.INSTALLER_PATH)
    inner = ["bash", "-c", local] if shell == "bash" else [pwsh, "-NoProfile", "-Command", local]
    try:
        r = subprocess.run(["script", "-q", "/dev/null", *inner], input="Q\n", capture_output=True, text=True, cwd=work, env=env, timeout=300)
        out, rc, err = r.stdout.replace("\r", ""), r.returncode, r.stderr
    except subprocess.TimeoutExpired as e:
        out, rc, err = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), -1, "timed out after 300 s"
    missing = [w for w in WANT if w not in out]
    ok = rc == 0 and not missing and "Report:" in out
    shutil.rmtree(work, ignore_errors=True)
    tail = [ln.replace(str(work), "<temporary HOME>") for ln in out.splitlines()[-16:]]
    return {"status": "passed" if ok else "failed", "exit": rc, "missing": missing, "stderr": err.strip()[-400:], "tail": tail}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", type=Path, default=REPO, help="the checkout whose installer files the local server serves")
    ap.add_argument("--pwsh", default=shutil.which("pwsh") or "pwsh")
    a = ap.parse_args(argv)
    plm.REPO = a.files.resolve()
    plm._published.cache_clear()
    plm.WANT[:] = WANT
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(plm.Mirror, directory=str(plm.REPO)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    commit = subprocess.run(["git", "-C", str(plm.REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    where = (f"this Mac (bash {plm.platform_bash()}, {a.pwsh}), a fresh empty scratch (temporary) HOME per run, the menu answered Q (Quit); "
             f"installer files from commit {commit}")
    replaced = [[plm.RAW, "a local web server serving the installer files at the same paths; ABSTRACT_SENTINEL_BASE set to the same server"]]
    proof = dblocks.load_proof()
    ok = True
    for bid in ("installer-bash", "installer-ps"):
        b = dblocks.BLOCKS[bid]
        res = run(b["code"], "bash" if b["shell"] == "bash" else "pwsh", base, a.pwsh)
        proof.setdefault("blocks", {})[dblocks.sha(b["code"])] = {
            "id": bid, "status": res["status"], "recorded": plm.now(), "where": where, "replaced": replaced,
            "source": "tools/sentinel-solution/lab/prove_discovery_start.py", "errors": [] if res["status"] == "passed" else [res],
            "read_back": "abstract-sentinel installed and opened on its Discovery section (items for the inventory here and inside Azure) and wrote its report"}
        ok = ok and res["status"] == "passed"
        print(bid, res["status"], res["missing"] or "", res["stderr"][-300:] if res["status"] != "passed" else "", "\n  " + "\n  ".join(res["tail"][-6:]))
    dblocks.PROOF.write_text(json.dumps(proof, indent=1, sort_keys=True) + "\n")
    srv.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
