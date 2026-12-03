"""The Abstract destination script (templates/azure/_modules/sentinel-abstract-destination.sh, run by
createAbstractDestination) against a fake Abstract API and a fake Key Vault: create, update keeping active, the refusals
connect-abstract.sh has, the read-back check, and secrets kept out of every message. Offline: it proves the logic, not the
live API (the lab proof against a real tenant is still to run)."""
import io
import json
import re
import subprocess
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = (REPO / "templates/azure/_modules/sentinel-abstract-destination.sh").read_text()
CODE = re.search(r"^exec python3 - <<'PY'\n(.*?)\nPY$", SCRIPT, re.S | re.M).group(1)
API_KEY, CLIENT_SECRET = "ak-SECRET-value/+=", "cs-SECRET-value&?"
DEST = {"name": "proof", "tenant_id": "t", "client_id": "c", "data_collection_endpoint": "https://dce",
        "data_collection_rule_id": "dcr-1", "log_stream_name": "Custom-AbstractEventLogs_CL"}


class FakeApi:
    def __init__(self, configs=(), corrupt_readback=False, fail_post=False):
        self.configs = {c["nanoid"]: dict(c) for c in configs}
        self.calls, self.corrupt, self.fail_post = [], corrupt_readback, fail_post

    def _form(self, req):
        ctype = req.headers.get("Content-type", "")
        boundary = ctype.split("boundary=")[-1]
        out = {}
        for part in req.data.decode().split("--" + boundary):
            m = re.search(r'name="([^"]+)"\r\n\r\n(.*)\r\n$', part, re.S)
            if m:
                out[m.group(1)] = m.group(2)
        return out

    def urlopen(self, req, timeout=None):
        assert req.headers["Authorization"] == "Bearer " + API_KEY
        u = urllib.parse.urlparse(req.full_url)
        q = urllib.parse.parse_qs(u.query)
        self.calls.append((req.get_method(), u.path))
        if req.get_method() == "GET" and u.path == "/v2/configurations/":
            items = [c for c in self.configs.values() if q["name"][0] in c["name"]]
            return self._ok({"items": items, "page_number": 1, "page_size": 100, "total_count": len(items)})
        if req.get_method() == "POST":
            if self.fail_post:
                raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(
                    json.dumps({"detail": f"rejected {self._form(req)['parameters']}"}).encode()))
            f = self._form(req)
            cid = f"new{len(self.configs)}"
            self.configs[cid] = {"nanoid": cid, "name": f["name"], "integration_id": f["integration_id"],
                                 "active": f["active"] == "true", "parameters": json.loads(f["parameters"])}
            return self._ok({"nanoid": cid})
        cid = u.path.rsplit("/", 1)[1]
        if req.get_method() == "PATCH":
            f = self._form(req)
            self.configs[cid].update(parameters=json.loads(f["parameters"]), active=f["active"] == "true")
            return self._ok({"nanoid": cid})
        c = dict(self.configs[cid])
        params = {**c["parameters"], "client_secret": "****"}
        if self.corrupt:
            params["data_collection_rule_id"] = "dcr-other"
        return self._ok({**c, "parameters": params})

    @staticmethod
    def _ok(body):
        r = io.BytesIO(json.dumps(body).encode())
        r.status = 200
        r.__enter__ = lambda *a: r
        r.__exit__ = lambda *a: False
        return r


def run(monkeypatch, tmp_path, api, dests=(DEST,), active="false", integration="default.azure_sentinel_destination.0_1_1"):
    out = tmp_path / "out.json"
    env = {"ABSTRACT_API": "https://api.example", "ABSTRACT_VENDOR": "v", "ABSTRACT_INTEGRATION_ID": integration,
           "ABSTRACT_ACTIVE": active, "DESTINATIONS": json.dumps(list(dests)),
           "API_KEY_SECRET_URI": "https://kv.vault.azure.net/secrets/abstract-api-key", "CLIENT_SECRET_URI": "",
           "CLIENT_SECRET": CLIENT_SECRET, "RBAC_WAIT_MINUTES": "1", "AZ_SCRIPTS_OUTPUT_PATH": str(out)}
    for k, v in env.items():
        monkeypatch.setenv(k, v)

    def fake_run(cmd, **kw):
        assert cmd[:4] == ["az", "keyvault", "secret", "show"] and "--id" in cmd
        return subprocess.CompletedProcess(cmd, 0, stdout=API_KEY + "\n", stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(urllib.request, "urlopen", api.urlopen)
    exec(compile(CODE, "sentinel-abstract-destination", "exec"), {"__name__": "__main__"})
    return json.loads(out.read_text())


import urllib.request  # noqa: E402


def test_creates_inactive_with_the_pinned_version_and_reads_back(monkeypatch, tmp_path, capsys):
    api = FakeApi()
    got = run(monkeypatch, tmp_path, api)
    (c,) = api.configs.values()
    assert c["integration_id"] == "default.azure_sentinel_destination.0_1_1" and c["active"] is False
    assert c["parameters"]["client_secret"] == CLIENT_SECRET
    assert got["destinations"][0]["action"] == "created" and got["destinations"][0]["verified"] is True
    assert API_KEY not in capsys.readouterr().out + json.dumps(got)


def test_one_destination_per_rule(monkeypatch, tmp_path):
    api = FakeApi()
    got = run(monkeypatch, tmp_path, api, dests=[DEST, {**DEST, "name": "proof-csl", "data_collection_rule_id": "dcr-2"}])
    assert [d["name"] for d in got["destinations"]] == ["proof", "proof-csl"]
    assert len(api.configs) == 2


def test_updates_in_place_and_keeps_active(monkeypatch, tmp_path):
    api = FakeApi([{"nanoid": "x1", "name": "proof", "integration_id": "default.azure_sentinel_destination.0_1_0",
                    "active": True, "parameters": {}}])
    got = run(monkeypatch, tmp_path, api, active="false")
    assert got["destinations"][0]["action"] == "updated" and api.configs["x1"]["active"] is True
    assert ("POST", "/v2/configurations/") not in api.calls


def test_refuses_a_duplicate_name(monkeypatch, tmp_path):
    same = {"name": "proof", "integration_id": "default.azure_sentinel_destination.0_1_1", "active": True, "parameters": {}}
    api = FakeApi([{**same, "nanoid": "a"}, {**same, "nanoid": "b"}])
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, api)
    assert not any(m in ("POST", "PATCH") for m, _ in api.calls)


def test_refuses_a_configuration_of_another_kind(monkeypatch, tmp_path):
    api = FakeApi([{"nanoid": "o", "name": "proof", "integration_id": "default.okta.1_0_0", "active": True, "parameters": {}}])
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, api)
    assert not any(m in ("POST", "PATCH") for m, _ in api.calls)


def test_read_back_mismatch_fails(monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, FakeApi(corrupt_readback=True))


def test_refuses_an_unknown_integration(monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, FakeApi(), integration="default.okta.1_0_0")


def test_secrets_are_scrubbed_from_an_api_error(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, FakeApi(fail_post=True))
    err = capsys.readouterr().err
    assert "creating destination" in err and "***" in err
    assert CLIENT_SECRET not in err and json.dumps(CLIENT_SECRET)[1:-1] not in err and API_KEY not in err


def test_existing_app_destination_carries_the_given_client_id(monkeypatch, tmp_path):
    """appMode Existing: the client ID comes from abstractClientId and the secret from the secure parameter."""
    api = FakeApi()
    run(monkeypatch, tmp_path, api, dests=[{**DEST, "client_id": "byo-client"}])
    (c,) = api.configs.values()
    assert c["parameters"]["client_id"] == "byo-client" and c["parameters"]["client_secret"] == CLIENT_SECRET


def test_an_empty_client_id_stops_before_any_write(monkeypatch, tmp_path):
    api = FakeApi()
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, api, dests=[{**DEST, "client_id": ""}])
    assert not any(m in ("POST", "PATCH") for m, _ in api.calls)
