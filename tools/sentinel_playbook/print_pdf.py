"""Print the released PDF of the playbook: build the page, serve it on 127.0.0.1, print it with Chromium, check its links.

    python -m tools.sentinel_playbook.print_pdf [--out docs/public/sentinel-guide/files/Abstract-Sentinel-Playbook.pdf]
        [--chromium PATH] [--playwright-core DIR]

--chromium defaults to env CHROMIUM, else the Playwright Chromium build or Google Chrome; --playwright-core to env
PLAYWRIGHT_CORE_DIR, else app/infra/node_modules/playwright-core (`pnpm install`). Every link to a file next to the page
is printed as a link to PUBLIC_BASE, and the run fails when the PDF still links a local address (the mirror's publish gate
refuses that PDF too). Rebuild docs/public/sentinel-guide first (python -m tools.sentinel_playbook.build --out ...), so the
PDF and the page it offers it from match."""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from .build import HERE, build

REPO = HERE.parents[1]
PUBLIC_BASE = "https://iamabs3c.github.io/abstract-cloud-templates/sentinel-guide/"
DEFAULT_OUT = REPO / "docs/public/sentinel-guide/files/Abstract-Sentinel-Playbook.pdf"
DRIVER = HERE / "print_pdf.mjs"
_PW = Path.home() / "Library/Caches/ms-playwright/chromium-1228"
CHROMIUM_CANDIDATES = (
    _PW / "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    _PW / "chrome-mac/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    _PW / "chrome-linux/chrome",
    Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
)


def link_report(pdf: bytes) -> dict:
    """The PDF's external link targets (/URI), its count of internal destinations (/Dest), and any target on a local host."""
    from tools.templates.publish import _LOCAL_HOST, pdf_link_targets

    uris = sorted(set(pdf_link_targets(pdf)))
    import zlib

    from tools.templates.publish import _PDF_STREAM

    plain = [pdf]
    for m in _PDF_STREAM.finditer(pdf):
        try:
            plain.append(zlib.decompressobj().decompress(m.group(1)))
        except zlib.error:
            continue
    return {"uris": uris, "dests": sum(len(re.findall(rb"/Dest\b", c)) for c in plain),
            "local": [u for u in uris if _LOCAL_HOST.match(u.strip())]}


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # one line per image is noise
        pass


def _serve(folder: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(_Quiet, directory=str(folder))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/index.html"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--chromium", default=os.environ.get("CHROMIUM") or next((str(p) for p in CHROMIUM_CANDIDATES if p.is_file()), ""))
    ap.add_argument("--playwright-core", default=os.environ.get("PLAYWRIGHT_CORE_DIR") or str(REPO / "app/infra/node_modules/playwright-core"))
    args = ap.parse_args(argv)
    if not args.chromium or not Path(args.chromium).is_file():
        ap.error("no Chromium: pass --chromium or set CHROMIUM")
    if not (Path(args.playwright_core) / "package.json").is_file():
        ap.error(f"no playwright-core at {args.playwright_core}: run pnpm install, or pass --playwright-core")
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        build(site)
        srv, url = _serve(site)
        try:
            pdf = Path(tmp) / "out.pdf"
            r = subprocess.run(["node", str(DRIVER), url, args.chromium, args.playwright_core, str(pdf), PUBLIC_BASE],
                               capture_output=True, text=True, timeout=600)
        finally:
            srv.shutdown()
            srv.server_close()
        if r.returncode != 0 or not pdf.is_file():
            print(r.stdout + r.stderr, file=sys.stderr)
            return 1
        data = pdf.read_bytes()
    rep = link_report(data)
    print(json.dumps({"driver": json.loads(r.stdout.strip().splitlines()[-1]), "bytes": len(data), "uris": len(rep["uris"]),
                      "dests": rep["dests"], "local": rep["local"],
                      "public_files": [u for u in rep["uris"] if u.startswith(PUBLIC_BASE)]}, indent=1))
    if rep["local"]:
        print("the PDF links a local address; not written", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
