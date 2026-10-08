"""Headless click-through of the full Launchpad page.

Starts the real server, then tools/launchpad/bin/clickthrough.mjs drives it in Chromium:
Home, each intent card, the first actions of Onboard (Mint, pick a source), the
templates-only flow and the template library. It fails on any page error or broken
view. Each check is a defect that shipped and that no string test caught: the home
page threw before drawing, the first click on Onboard swapped in an old one-team
screen, the templates card opened a library where every template errored, and quoted
values rendered as a literal &#39;.

Skips cleanly when node, the Playwright Chromium build, or playwright-core (installed
by `pnpm install` under app/infra) is missing. Needs a local port, so it must run
outside a sandbox that forbids binding."""
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
LAUNCHPAD = REPO / "tools" / "launchpad" / "launchpad.py"
DRIVER = REPO / "tools" / "launchpad" / "bin" / "clickthrough.mjs"
PW_CORE = REPO / "app" / "infra" / "node_modules" / "playwright-core"
CHROMIUM_DIR = Path.home() / "Library" / "Caches" / "ms-playwright" / "chromium-1228"
CHROMIUM = next((p for p in (
    CHROMIUM_DIR / "chrome-mac-arm64" / "Google Chrome for Testing.app" / "Contents" / "MacOS" / "Google Chrome for Testing",
    CHROMIUM_DIR / "chrome-mac" / "Google Chrome for Testing.app" / "Contents" / "MacOS" / "Google Chrome for Testing",
    CHROMIUM_DIR / "chrome-linux" / "chrome",
) if p.exists()), None)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


needs_browser = [
    pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed"),
    pytest.mark.skipif(CHROMIUM is None, reason=f"no Playwright Chromium under {CHROMIUM_DIR}"),
    pytest.mark.skipif(not PW_CORE.exists(), reason="playwright-core missing: run pnpm install"),
]


def _drive(mode, extra_env):
    port = _free_port()
    # A clean environment: any LAUNCHPAD_* setting (export-only, light, a bind) would
    # serve a different page from the one under test.
    env = {k: v for k, v in os.environ.items() if not k.startswith("LAUNCHPAD_")}
    env.update(extra_env)
    srv = subprocess.Popen([sys.executable, "-u", str(LAUNCHPAD), "--no-open", "--port", str(port)],
                           env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base, timeout=1).read()
                break
            except OSError:
                if srv.poll() is not None:
                    pytest.fail(f"server exited: {srv.stdout.read()}")
                time.sleep(0.1)
        else:
            pytest.fail("server did not answer within 10 s")
        run = subprocess.run(["node", str(DRIVER), base, str(CHROMIUM), str(PW_CORE.resolve()), mode],
                             capture_output=True, text=True, timeout=180)
        assert run.returncode == 0, run.stdout + run.stderr
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()


@needs_browser[0]
@needs_browser[1]
@needs_browser[2]
def test_the_launchpad_page_survives_a_click_through():
    _drive("local", {})


@needs_browser[0]
@needs_browser[1]
@needs_browser[2]
def test_the_hosted_page_never_collects_or_sends_an_api_key():
    """Export-only, the full page: no key field on the onboarding form or in Settings,
    no request to the API proxy, and a rejected account edit does not leave the trust
    pack holding a value the field no longer shows (PR #46 review)."""
    _drive("hosted", {"LAUNCHPAD_EXPORT_ONLY": "1"})
