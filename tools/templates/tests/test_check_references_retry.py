"""check-references.py gates every release, so one network hiccup must not stop a good release, while a
page that really moved or vanished must still fail at once. Measured 2026-10-11: one of five full runs
reported "87 checked, 1 failed" and the next four passed - a transient failure, with no retry."""
import importlib.util
import io
import urllib.error
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "tools" / "guides" / "check-references.py"
spec = importlib.util.spec_from_file_location("check_references", SCRIPT)
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)

ENTRY = {"topic_id": "x", "title": "Pull messages", "url": "https://docs.cloud.google.com/pubsub/docs/pull"}


class Page(io.BytesIO):
    status = 200

    def __init__(self, body=b"<title>Pull messages | Pub/Sub</title>"):
        super().__init__(body)

    def geturl(self):
        return ENTRY["url"]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def scripted(monkeypatch, *answers):
    calls = []

    def urlopen(req, timeout=None):
        a = answers[len(calls)]
        calls.append(a)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def test_a_dropped_connection_is_retried_and_then_passes(monkeypatch):
    calls = scripted(monkeypatch, urllib.error.URLError("connection reset"), Page())
    assert cr.check(ENTRY) == [] and len(calls) == 2


def test_a_server_error_or_rate_limit_is_retried(monkeypatch):
    err = lambda code: urllib.error.HTTPError(ENTRY["url"], code, "x", {}, None)  # noqa: E731
    calls = scripted(monkeypatch, err(503), err(429), Page())
    assert cr.check(ENTRY) == [] and len(calls) == 3


def test_a_page_that_is_gone_fails_at_once(monkeypatch):
    calls = scripted(monkeypatch, urllib.error.HTTPError(ENTRY["url"], 404, "x", {}, None))
    assert cr.check(ENTRY) == ["HTTP 404"] and len(calls) == 1


def test_a_failure_that_lasts_is_reported_after_three_tries(monkeypatch):
    calls = scripted(monkeypatch, *[urllib.error.URLError("down")] * 3)
    assert cr.check(ENTRY)[0].startswith("could not fetch") and len(calls) == 3


# Round 3 NM2: the retry covered urlopen() only. A connection dropped while the BODY is read raises from read():
# http.client.IncompleteRead (an HTTPException) or ssl.SSLEOFError (an OSError, not a ConnectionError). It escaped
# the retry, and main() had no guard, so one truncated reply crashed the whole release gate with a traceback.
class Truncated(Page):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def read(self, *a):
        raise self.error


def test_a_body_cut_off_mid_read_is_retried_and_then_passes(monkeypatch):
    import http.client
    import ssl
    calls = scripted(monkeypatch, Truncated(http.client.IncompleteRead(b"partial", 1000)),
                     Truncated(ssl.SSLEOFError("EOF occurred in violation of protocol")), Page())
    assert cr.check(ENTRY) == [] and len(calls) == 3


def test_one_entry_that_crashes_is_a_fail_line_and_the_rest_are_still_checked(monkeypatch, tmp_path, capsys):
    cat = tmp_path / "google.json"
    cat.write_text('[{"topic_id": "a", "title": "A", "url": "https://example.com/a"},'
                   ' {"topic_id": "b", "title": "B", "url": "https://example.com/b"}]')
    monkeypatch.setattr(cr, "CATALOGUE", cat)
    seen = []

    def check(entry, timeout=30):
        seen.append(entry["topic_id"])
        if entry["topic_id"] == "a":
            raise ValueError("something nobody expected")
        return []
    monkeypatch.setattr(cr, "check", check)
    assert cr.main([]) == 1
    out = capsys.readouterr().out
    assert seen == ["a", "b"]
    assert "FAIL a:" in out and "something nobody expected" in out and "ok   b:" in out and "2 checked, 1 failed" in out
