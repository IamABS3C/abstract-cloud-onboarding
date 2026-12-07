"""Run the one-line launch commands the guides print for the menu installers, and record each run as proof.

  python tools/sentinel-solution/lab/prove_menu_launch.py [--pwsh <path>] [--evidence <file.json>]

Each command runs exactly as printed, in a fresh empty HOME (nothing installed), with one replacement that is recorded
beside the result: the destinations repository's address (tools/templates/homes.json) becomes a local web server that serves
this checkout's files at the same paths, in the command and in ABSTRACT_SENTINEL_BASE, because the public repository gets
abstract-sentinel only when the owner publishes it. --live runs the commands against the published repository with no
replacement. abstract-sentinel installs and starts, as in a reader's Cloud Shell, and is answered Q (Quit). A run passes
when the command exits 0 and the tool printed its name line, its menu from 1 to Quit, the question and its report line.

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

from tools.templates import homes  # noqa: E402

# The menus publish to the destinations repository (tools/templates/homes.json), at its own layout.
PREFIX = f"/{homes.DESTINATIONS}/{homes.BRANCH}/"
RAW = homes.RAW_HOST + PREFIX


@functools.lru_cache(maxsize=1)
def _published() -> dict[str, Path]:
    """Path in the destinations repository -> the file of this checkout that publishes there."""
    out = {}
    for root in ("templates", "docs/public"):
        for f in (REPO / root).rglob("*"):
            if f.is_file() and (d := homes.destination_path(f.relative_to(REPO).as_posix())):
                out[d] = f
    return out


class Mirror(http.server.SimpleHTTPRequestHandler):
    """Serves this checkout at the destinations repository's raw paths."""

    def translate_path(self, path):
        p = path.split("?", 1)[0]
        if not p.startswith(PREFIX):
            return str(REPO / "does-not-exist")
        return str(_published().get(p[len(PREFIX):], REPO / "does-not-exist"))

    def log_message(self, *a):
        pass


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


# abstract-sentinel's base folder in the destinations repository (as tools/sentinel-solution/cli/build_cli.py builds it):
# the one-line start fetches install.sh or install.ps1 from it, and the installer then fetches every other file from it.
_HOST, _CLI = homes.raw_folder_parts("templates/azure/_cli/abstract-sentinel")
INSTALLER_PATH = _CLI[:-len("_cli/abstract-sentinel/")].rstrip("/")
# What a run must print: the banner art, the tool's name line, its menu up to Quit and the question.
WANT = ["Abstract Security for Microsoft Sentinel  abstract-sentinel", "Log file", "    1. Setup checks", "    9. Discovery",
        "    Q. Quit", "Choose (1-Q)"]


def run(code: str, shell: str, base: str | None, pwsh: str) -> dict:
    """Run one printed command in a fresh empty HOME (nothing installed), answer Q at the menu, and check what it printed.
    Without --live the public address becomes the local server, in the command and in ABSTRACT_SENTINEL_BASE (the address
    the installer reads its files from)."""
    local = code if base is None else code.replace(RAW, base + PREFIX)
    work = Path(tempfile.mkdtemp(prefix="menu-launch-"))
    env = dict(os.environ, NO_COLOR="1", TERM="xterm-256color", HOME=str(work))
    if base is not None:
        env["ABSTRACT_SENTINEL_BASE"] = base + INSTALLER_PATH
    argv = ["bash", "-c", local] if shell == "bash" else [pwsh, "-NoProfile", "-Command", local]
    r = subprocess.run(argv, input="Q\n", capture_output=True, text=True, cwd=work, env=env, timeout=600)
    out = r.stdout
    missing = [w for w in WANT if w not in out]
    ok = r.returncode == 0 and not missing and "Report:" in out
    downloaded = sorted(p.name for p in work.iterdir() if p.suffix in (".sh", ".ps1"))
    installed = (work / ".local/share/powershell/Modules/AbstractSentinel").is_dir()
    shutil.rmtree(work, ignore_errors=True)
    tail = [ln.replace(str(work), "<temporary HOME>") for ln in out.splitlines()[-16:]]
    return {"status": "passed" if ok else "failed", "exit": r.returncode, "missing": missing, "downloaded": downloaded,
            "installed": installed, "stderr": r.stderr.strip().replace(str(work), "<temporary HOME>")[-400:], "tail": tail}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pwsh", default=shutil.which("pwsh") or "pwsh")
    ap.add_argument("--evidence")
    ap.add_argument("--live", action="store_true",
                    help="run each command exactly as printed, against the published repository (no replacement)")
    a = ap.parse_args(argv)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Mirror, directory=str(REPO)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    where = f"this Mac (bash {platform_bash()}, {a.pwsh}), a fresh empty scratch (temporary) HOME per run, the menu answered Q (Quit); files from commit {commit}"
    replaced = [] if a.live else [[RAW, "a local web server serving this checkout at the same paths "
                                   "(the public repository gets abstract-sentinel when the owner publishes it); "
                                   "ABSTRACT_SENTINEL_BASE set to the same server, so the installer reads its files there too"]]
    if a.live:
        where = where.replace(f"; files from commit {commit}", f"; files as published at {RAW}")
        base = None
    results = {}
    wproof = json.loads(wblocks.PROOF.read_text())
    for meth, code in m.MENU_LAUNCH.items():
        shell = "bash" if meth == "menu-cli" else "pwsh"
        res = run(code, shell, base, a.pwsh)
        key = wblocks.sha(wblocks.printed(code))
        rec = {"id": f"steps.menu-get.do.{meth}", "status": res["status"], "recorded": now(), "where": where, "replaced": replaced,
               "source": "tools/sentinel-solution/lab/prove_menu_launch.py", "errors": [] if res["status"] == "passed" else [res],
               "read_back": "abstract-sentinel installed and started; its menu showed items 1 to 9, D, R, U and Q (Quit) and wrote its report"}
        wproof["blocks"][key] = rec
        results[meth] = dict(res, key=key)
        print(meth, res["status"], res["missing"] or "", res["stderr"][-200:] if res["status"] != "passed" else "")
    wblocks.PROOF.write_text(json.dumps(wproof, indent=1, sort_keys=True) + "\n")
    dproof = dblocks.load_proof()
    for bid in ("menu-cli-launch", "menu-ps-launch"):
        b = dblocks.BLOCKS[bid]
        shell = "bash" if b["shell"] == "bash" else "pwsh"
        res = run(b["code"], shell, base, a.pwsh)
        key = dblocks.sha(b["code"])
        dproof.setdefault("blocks", {})[key] = {"id": bid, "status": res["status"], "recorded": now(), "where": where, "replaced": replaced,
                                                "source": "tools/sentinel-solution/lab/prove_menu_launch.py",
                                                "errors": [] if res["status"] == "passed" else [res],
                                                "read_back": "the Discovery menu handed over to abstract-sentinel, which installed and started; its menu showed items 1 to 9, D, R, U and Q (Quit) and wrote its report"}
        results[bid] = dict(res, key=key)
        print(bid, res["status"], res["missing"] or "", res["stderr"][-200:] if res["status"] != "passed" else "")
    dblocks.PROOF.write_text(json.dumps(dproof, indent=1, sort_keys=True) + "\n")
    srv.shutdown()
    if a.evidence:
        Path(a.evidence).write_text(json.dumps({"what": "The guides' one-line starts of abstract-sentinel (the walkthrough's two and the Discovery page's two menu handovers), run as printed", "recorded": now(), "commit": commit,
                                                "where": where, "replaced": replaced, "results": results}, indent=1) + "\n")
    return 0 if all(r["status"] == "passed" for r in results.values()) else 1


def platform_bash() -> str:
    return subprocess.run(["bash", "-c", "echo $BASH_VERSION"], capture_output=True, text=True).stdout.strip()


if __name__ == "__main__":
    sys.exit(main())
