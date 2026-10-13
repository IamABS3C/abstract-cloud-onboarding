"""A hosted Launchpad must never receive a customer's Abstract API key.

Until 2026-10-07 the export-only mode refused only the routes that shell out, and
/api/abstract/request was "deliberately NOT refused": a public App Runner instance
would have accepted every visitor's API key in the POST body and forwarded it. The
proxy is now refused, before the body is read, whenever LAUNCHPAD_EXPORT_ONLY is set
or the server is bound off loopback, and /api/bootstrap says so.

Each refusal case asserts the response KIND as well as the status: the token and Host
guards also answer 403, and a test that checked only the status would pass without
ever reaching the new gate."""
import importlib.util
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

LAUNCHPAD = Path(__file__).resolve().parents[3] / "tools" / "launchpad" / "launchpad.py"


@pytest.fixture(scope="module")
def lp():
    spec = importlib.util.spec_from_file_location("launchpad_under_test", LAUNCHPAD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def server(lp, monkeypatch):
    calls = []

    def sentinel(base, key, tenant, payload):
        calls.append(key)
        return 200, {"ok": True}

    monkeypatch.setattr(lp, "ABS_ACTIONS", {"verify": sentinel})
    monkeypatch.setattr(lp, "ACCESS_CODE", "")
    # /api/bootstrap runs preflight(), which asks every local AWS profile who it is, one after another.
    # On a machine with five profiles that took 12.8 s (measured 2026-10-12) and the 10 s request below
    # timed out. These tests are about the API key, not AWS: answer as if no AWS CLI were installed.
    real_which = lp.shutil.which
    monkeypatch.setattr(lp.shutil, "which", lambda name, *a, **k: None if name == "aws" else real_which(name, *a, **k))
    # The test server itself always listens on loopback; BIND_HOST is what the gate
    # reads, so it is patched independently of the real socket.
    srv = ThreadingHTTPServer(("127.0.0.1", 0), lp.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None):
        req = urllib.request.Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "X-Launchpad-Token": lp.SESSION_TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    yield call, calls
    srv.shutdown()
    srv.server_close()


PROXY_BODY = {"action": "verify", "key": "customer-api-key", "tenant": "",
              "base": "https://api.abstractsecurity.app", "payload": {}}


@pytest.mark.parametrize("export_only,bind", [(True, "127.0.0.1"),
                                              (False, "0.0.0.0"),
                                              (True, "0.0.0.0")])
def test_a_hosted_launchpad_refuses_the_api_proxy_without_reading_the_key(
        lp, server, monkeypatch, export_only, bind):
    call, calls = server
    monkeypatch.setattr(lp, "EXPORT_ONLY", export_only)
    monkeypatch.setattr(lp, "BIND_HOST", bind)
    status, body = call("/api/abstract/request", PROXY_BODY)
    assert status == 403
    assert body["kind"] == "api_proxy_refused"
    assert calls == []
    status, boot = call("/api/bootstrap")
    assert status == 200 and boot["apiProxy"] is False and boot["apiProxyReason"]


def test_the_local_tool_still_proxies_the_api(lp, server, monkeypatch):
    """Positive control: on loopback, not export-only, the call reaches the action."""
    call, calls = server
    monkeypatch.setattr(lp, "EXPORT_ONLY", False)
    monkeypatch.setattr(lp, "BIND_HOST", "127.0.0.1")
    status, body = call("/api/abstract/request", PROXY_BODY)
    assert status == 200 and body["status"] == 200
    assert calls == ["customer-api-key"]
    assert call("/api/bootstrap")[1]["apiProxy"] is True


def test_template_generation_still_works_when_hosted(lp, server, monkeypatch):
    call, _ = server
    monkeypatch.setattr(lp, "EXPORT_ONLY", True)
    monkeypatch.setattr(lp, "BIND_HOST", "0.0.0.0")
    status, body = call("/api/templates/generate",
                        {"kind": "cfn", "scenario": "kinesis",
                         "options": {"region": "us-east-1", "stream": "s"}})
    assert status == 200 and body.get("files"), body


def test_both_pages_hide_the_key_field_when_the_proxy_is_refused():
    """The pages read bootstrap.apiProxy and short-circuit abs() before any request."""
    static = LAUNCHPAD.parent / "static"
    for name in ("index.html", "index-light.html"):
        text = (static / name).read_text()
        assert "const HOSTED = () => BOOT.apiProxy === false;" in text, name
        assert "if(HOSTED()) return" in text, name
