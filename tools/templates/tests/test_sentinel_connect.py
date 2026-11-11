"""connect-abstract.sh creates or updates the Abstract Sentinel destination from the solution's deployment outputs.

The script runs for real; only `az` and `curl` are fakes placed first on PATH, so no test touches a network. The fake
curl reads the -K config file the script writes (that is where headers and form values live, never argv), keeps a
small in-memory API in a JSON file, and logs every request."""
import json
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).resolve().parents[3] / "templates" / "azure" / "azure-destination-sentinel-solution"
          / "scripts" / "connect-abstract.sh")
CLIENT_SECRET = "ENTRA-SECRET-aa11bb22cc33"
API_KEY = "ABSTRACT-KEY-dd44ee55ff66"

FAKE_CURL = r'''#!/usr/bin/env python3
import json, os, sys, urllib.parse as up
a = sys.argv[1:]
cfg = open(a[a.index("-K") + 1]).read().splitlines() if "-K" in a else []
out = a[a.index("-o") + 1]
def val(line): return line.split(" = ", 1)[1][1:-1].replace('\\"', '"').replace("\\\\", "\\")
url = [val(l) for l in cfg if l.startswith("url = ")][0]
method = [val(l) for l in cfg if l.startswith("request = ")][0]
headers = [val(l) for l in cfg if l.startswith("header = ")]
form = dict(val(l).split("=", 1) for l in cfg if l.startswith("form-string = "))
sf = os.environ["STATE"] + "/state.json"
st = json.load(open(sf)) if os.path.exists(sf) else {"items": []}
open(os.environ["STATE"] + "/curl.log", "a").write(json.dumps(
    {"argv": a, "method": method, "url": url, "headers": headers, "form": form}) + "\n")
path = up.urlparse(url).path
code, body = 200, {}
if os.environ.get("FAIL_ON") == method:
    code, body = 422, {"detail": [{"input": form.get("parameters", "")}]}
    if os.environ.get("ECHO_FORMS"):
        sec = json.loads(form["parameters"])["client_secret"]
        code, body = 422, {"detail": [{"input": form["parameters"]}], "raw": sec, "url": up.quote(sec, safe=""), "plus": up.quote_plus(sec)}
elif path == "/v2/integrations/versions/":
    body = [{"prefix": "x", "versions": [{"integration_id": "default.azure_sentinel_destination.0_9_9", "is_latest": True}]}]
elif method == "GET" and path == "/v2/configurations/":
    q = up.parse_qs(up.urlparse(url).query)
    n = q.get("name", [""])[0]
    num = int(q.get("page_number", ["1"])[0])
    size = int(os.environ.get("PAGE_SIZE") or q.get("page_size", ["100"])[0])  # PAGE_SIZE forces small pages
    items = [i for i in st["items"] if n in i["name"]]  # the API's name filter is not an exact match
    body = {"total_count": len(items), "page_number": num, "page_size": size, "items": items[(num - 1) * size:num * size]}
elif method == "POST":
    item = {"nanoid": "cfg%d" % (len(st["items"]) + 1), "name": form["name"], "integration_id": form["integration_id"],
            "active": form["active"] == "true", "parameters": json.loads(form["parameters"])}
    st["items"].append(item); code, body = 201, item
elif method == "PATCH":
    item = [i for i in st["items"] if i["nanoid"] == path.rsplit("/", 1)[1]][0]
    item["parameters"] = json.loads(form["parameters"]); item["active"] = form["active"] == "true"; body = item
elif method == "GET":
    item = [i for i in st["items"] if i["nanoid"] == path.rsplit("/", 1)[1]][0]
    body = dict(item, parameters=dict(item["parameters"], client_secret="***************"))
json.dump(st, open(sf, "w"))
open(out, "w").write(json.dumps(body))
sys.stdout.write(str(code))
'''

FAKE_AZ = r'''#!/usr/bin/env python3
import json, os, sys
a = " ".join(sys.argv[1:])
open(os.environ["STATE"] + "/az.env", "a").write(json.dumps(dict(os.environ)) + "\n")
open(os.environ["STATE"] + "/az.log", "a").write(a + "\n")
dep = json.load(open(os.environ["STATE"] + "/deployment.json"))
if a.startswith("deployment group show"): print(json.dumps(dep))
elif a.startswith("ad sp show"): print("11111111-aaaa-bbbb-cccc-222222222222")
elif a.startswith("account show"): print("tenant-from-account")
elif a.startswith("keyvault secret show"):
    print(open(os.environ["STATE"] + ("/kv-client" if "client-secret" in a else "/kv-api")).read())
else: sys.exit("fake az: unhandled " + a)
'''

NEW = {"outputs": {"abstractDestination": {"value": {
    "tenant_id": "tenant-1", "data_collection_endpoint": "https://dce.example.ingest.monitor.azure.com",
    "data_collection_rule_id": "dcr-abc123", "log_stream_name": "Custom-AbstractEventLogs_CL"}}},
    "principalId": "pppp"}
OLD = {"outputs": {"dataCollectionEndpointUrl": {"value": "https://old.ingest.monitor.azure.com"},
                   "dataCollectionRuleImmutableId": {"value": "dcr-old999"},
                   "logStreamName": {"value": "Custom-Old_CL"}}, "principalId": "pppp"}


@pytest.fixture
def env(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for n, body in (("curl", FAKE_CURL), ("az", FAKE_AZ)):
        (bin_ / n).write_text(body)
        (bin_ / n).chmod((bin_ / n).stat().st_mode | stat.S_IXUSR)
    (tmp_path / "deployment.json").write_text(json.dumps(NEW))
    (tmp_path / "kv-client").write_text(CLIENT_SECRET)
    (tmp_path / "kv-api").write_text(API_KEY)
    return {"PATH": f"{bin_}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
            "STATE": str(tmp_path)}


ARGS = ["--resource-group", "rg", "--deployment", "dep", "--name", "Test Dest", "--vendor-account", "VA1",
        "--api", "https://api.example.test", "--client-secret-uri", "https://kv/secrets/client-secret",
        "--api-key-uri", "https://kv/secrets/api-key"]


def run(env, *extra, args=ARGS):
    return subprocess.run(["bash", str(SCRIPT), *args, *extra], env=env, capture_output=True, text=True, timeout=60)


def calls(env):
    p = Path(env["STATE"]) / "curl.log"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_connect_creates_with_outputs(env):
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    posts = [c for c in calls(env) if c["method"] == "POST"]
    assert len(posts) == 1
    p = posts[0]
    assert p["url"] == "https://api.example.test/v2/configurations/"
    assert "X-AS-Vendor-Account-ID: VA1" in p["headers"]
    assert p["form"]["integration_id"] == "default.azure_sentinel_destination.0_1_1"
    assert p["form"]["name"] == "Test Dest"
    assert json.loads(p["form"]["parameters"]) == {
        "tenant_id": "tenant-1", "client_id": "11111111-aaaa-bbbb-cccc-222222222222", "client_secret": CLIENT_SECRET,
        "data_collection_endpoint": "https://dce.example.ingest.monitor.azure.com",
        "data_collection_rule_id": "dcr-abc123", "log_stream_name": "Custom-AbstractEventLogs_CL"}
    assert "read back" in r.stdout


def test_connect_is_idempotent(env):
    assert run(env).returncode == 0
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    second = calls(env)[-4:]  # the second run: versions-free list, patch, read-back
    assert [c["method"] for c in calls(env)].count("POST") == 1
    assert any(c["method"] == "PATCH" and c["url"].endswith("/v2/configurations/cfg1") for c in second)
    state = json.loads((Path(env["STATE"]) / "state.json").read_text())
    assert len(state["items"]) == 1
    patch = [c for c in calls(env) if c["method"] == "PATCH"][0]
    assert patch["form"]["active"] == "true" and "name" not in patch["form"]


def test_secrets_never_printed_or_put_on_a_command_line(env):
    for extra in ([], ["--dry-run"], []):
        r = run(env, *extra)
        assert r.returncode == 0, r.stdout + r.stderr
        for s in (CLIENT_SECRET, API_KEY):
            assert s not in r.stdout + r.stderr
    for c in calls(env):
        for s in (CLIENT_SECRET, API_KEY):
            assert s not in " ".join(c["argv"])
    az = (Path(env["STATE"]) / "az.log").read_text()
    assert CLIENT_SECRET not in az and API_KEY not in az


def test_az_and_curl_do_not_inherit_the_secrets(env):
    env = {**env, "AZURE_CLIENT_SECRET": "env-secret-1", "ABSTRACT_API_KEY": "env-key-2"}
    args = [a for a in ARGS if "kv/secrets" not in a and a not in ("--client-secret-uri", "--api-key-uri")]
    assert run(env, args=args).returncode == 0
    az_env = (Path(env["STATE"]) / "az.env").read_text()
    for s in ("env-secret-1", "env-key-2"):
        assert s not in az_env
    # secrets read from Key Vault are not in az's environment either
    assert run(env).returncode == 0
    az_env = (Path(env["STATE"]) / "az.env").read_text()
    assert CLIENT_SECRET not in az_env and API_KEY not in az_env


def test_error_body_is_redacted_and_exits_nonzero(env):
    r = run({**env, "FAIL_ON": "POST"})
    assert r.returncode == 1
    assert "HTTP 422" in r.stderr
    assert CLIENT_SECRET not in r.stdout + r.stderr


def test_error_redacts_json_escaped_and_url_encoded_secrets(env):
    tricky = 'qu"ote\\back slash&x'
    (Path(env["STATE"]) / "kv-client").write_text(tricky)
    env = {**env, "FAIL_ON": "POST", "ECHO_FORMS": "1"}
    r = run(env)
    assert r.returncode == 1
    assert "HTTP 422" in r.stderr
    import urllib.parse
    for form in (tricky, json.dumps(tricky)[1:-1], urllib.parse.quote(tricky, safe=""), urllib.parse.quote_plus(tricky)):
        assert form not in r.stdout + r.stderr
    assert "ote" not in r.stderr.replace("quote", "")  # nothing of the secret's fragments survives the body


def test_dry_run_makes_no_write_call(env):
    r = run(env, "--dry-run")
    assert r.returncode == 0, r.stdout + r.stderr
    assert {c["method"] for c in calls(env)} == {"GET"}
    assert "plan: create destination 'Test Dest'" in r.stdout
    assert "dcr-abc123" in r.stdout
    # and the plan says update once it exists
    run(env)
    r2 = run(env, "--dry-run")
    assert "plan: update destination 'Test Dest'" in r2.stdout


@pytest.mark.parametrize("drop", ["--resource-group", "--deployment", "--name", "--vendor-account"])
def test_missing_required_flag_exits_2_with_usage(env, drop):
    args = list(ARGS)
    i = args.index(drop)
    del args[i:i + 2]
    r = run(env, args=args)
    assert r.returncode == 2
    assert drop in r.stderr and "connect-abstract.sh" in r.stderr
    assert calls(env) == []


def test_falls_back_to_the_older_output_names(env):
    (Path(env["STATE"]) / "deployment.json").write_text(json.dumps(OLD))
    r = run(env, "--client-id", "explicit-client")
    assert r.returncode == 0, r.stdout + r.stderr
    p = json.loads([c for c in calls(env) if c["method"] == "POST"][0]["form"]["parameters"])
    assert p["data_collection_endpoint"] == "https://old.ingest.monitor.azure.com"
    assert p["data_collection_rule_id"] == "dcr-old999" and p["log_stream_name"] == "Custom-Old_CL"
    assert p["tenant_id"] == "tenant-from-account" and p["client_id"] == "explicit-client"
    assert "ad sp show" not in (Path(env["STATE"]) / "az.log").read_text()


def test_secrets_can_come_from_the_environment(env):
    args = [a for a in ARGS if "kv/secrets" not in a and a not in ("--client-secret-uri", "--api-key-uri")]
    r = run({**env, "AZURE_CLIENT_SECRET": "env-secret-1", "ABSTRACT_API_KEY": "env-key-2"}, args=args)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "keyvault" not in (Path(env["STATE"]) / "az.log").read_text()
    assert "env-secret-1" not in r.stdout + r.stderr


def test_latest_integration_id_uses_the_versions_lookup(env):
    r = run(env, "--integration-id", "latest")
    assert r.returncode == 0, r.stdout + r.stderr
    post = [c for c in calls(env) if c["method"] == "POST"][0]
    assert post["form"]["integration_id"] == "default.azure_sentinel_destination.0_9_9"


def test_inactive_creates_switched_off_and_update_keeps_state(env):
    assert run(env, "--inactive").returncode == 0
    assert [c for c in calls(env) if c["method"] == "POST"][0]["form"]["active"] == "false"
    assert run(env).returncode == 0
    assert [c for c in calls(env) if c["method"] == "PATCH"][0]["form"]["active"] == "false"


def seed(env, *items):
    """Configurations already on the instance, as the fake API stores them."""
    (Path(env["STATE"]) / "state.json").write_text(json.dumps({"items": [
        {"nanoid": f"pre{i}", "name": n, "integration_id": integ, "active": True, "parameters": {}}
        for i, (n, integ) in enumerate(items, 1)]}))


@pytest.mark.parametrize("dry", [False, True])
def test_refuses_to_update_a_configuration_of_another_kind(env, dry):
    seed(env, ("Test Dest", "default.aws_s3_source.1_0_0"))
    r = run(env, *(["--dry-run"] if dry else []))
    assert r.returncode == 1
    assert "pre1" in r.stderr and "not an Azure Sentinel Destination" in r.stderr and "default.aws_s3_source.1_0_0" in r.stderr
    assert {c["method"] for c in calls(env)} == {"GET"}  # nothing written
    assert "plan:" not in r.stdout


def test_updates_a_sentinel_destination_of_any_version(env):
    seed(env, ("Test Dest", "default.azure_sentinel_destination.0_0_9"))
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [c["url"] for c in calls(env) if c["method"] == "PATCH"] == ["https://api.example.test/v2/configurations/pre1"]


def test_a_name_that_only_contains_this_one_is_not_a_match(env):
    seed(env, ("Test Dest old", "default.aws_s3_source.1_0_0"))
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [c["method"] for c in calls(env)].count("POST") == 1 and not [c for c in calls(env) if c["method"] == "PATCH"]


def test_duplicate_name_on_a_later_page_is_caught(env):
    seed(env, ("Test Dest", "default.azure_sentinel_destination.0_1_1"), ("Test Dest x", "default.aws_s3_source.1_0_0"),
         ("Test Dest", "default.azure_sentinel_destination.0_1_1"))
    r = run({**env, "PAGE_SIZE": "1"})
    assert r.returncode == 1
    assert "2 configurations are already named 'Test Dest'" in r.stderr
    gets = [c["url"] for c in calls(env) if "/v2/configurations/?" in c["url"]]
    assert any("page_number=3" in u for u in gets)  # it read past the first match
    assert {c["method"] for c in calls(env)} == {"GET"}


@pytest.mark.parametrize("api", ["http://api.example.test", "api.example.test", "ftp://api.example.test"])
def test_api_must_be_https(env, api):
    args = list(ARGS)
    args[args.index("--api") + 1] = api
    r = run(env, args=args)
    assert r.returncode == 1
    assert "--api must be an https:// address" in r.stderr
    assert calls(env) == [] and not (Path(env["STATE"]) / "az.log").exists()


def test_dry_run_does_not_read_the_client_secret(env):
    r = run(env, "--dry-run")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "client_secret             (will be read)" in r.stdout
    az = (Path(env["STATE"]) / "az.log").read_text()
    assert "secrets/client-secret" not in az  # the Entra secret stays in Key Vault
    assert "secrets/api-key" in az  # the API key is still needed to look the destination up
    # and a real run does read it
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "secrets/client-secret" in (Path(env["STATE"]) / "az.log").read_text()
    assert "client_secret             (set, hidden)" in r.stdout


def test_dry_run_still_needs_a_client_secret_source(env):
    args = [a for a in ARGS if a not in ("--client-secret-uri", "https://kv/secrets/client-secret")]
    r = run(env, "--dry-run", args=args)
    assert r.returncode == 1 and "no client secret" in r.stderr
