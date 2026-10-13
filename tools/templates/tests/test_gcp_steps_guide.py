"""tools/guides/steps/gcp.yml: the step-by-step guide the app and docs/public/gcp/STEP-BY-STEP.md render.

It is a third way to build what the guided script and the templates build, so it must build the same thing: the
same names, the same subscription settings, a sink filter that routes what the chosen audit level turns on, and
the roles of permissions.json. Every command must survive the copy (one line, no comment, no shell variable, a
scope on every scoped gcloud command, never a whole-policy write).
"""
import re
import subprocess
from pathlib import Path

import yaml

from tools.templates import steps

REPO = Path(__file__).resolve().parents[3]
DOC = steps.load(REPO / "tools" / "guides" / "steps" / "gcp.yml")
SCRIPT = (REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh").read_text()
ROUTES = REPO / "tools" / "gcp-guided-setup" / "sink_routes.py"


def runs():
    return [it["run"] for _, it in steps.lines(DOC) if "run" in it]


def step(sid):
    return next(s for s in DOC["steps"] if s["id"] == sid)


def test_the_gate_finds_nothing():
    assert steps.problems(DOC) == []


def test_the_gate_refuses_what_breaks_a_paste():
    for bad in ["gcloud organizations set-iam-policy ORG_ID policy.yaml", "export P=x", "gcloud pubsub topics list",
                "gcloud pubsub topics list --project=$P", "gcloud x --project=p # note", "gcloud x \\"]:
        assert steps.command_problems(bad), bad


def test_every_path_says_something_on_every_step_it_shows():
    for s in DOC["steps"]:
        shown = s.get("when", {}).get("path", list(steps.PATHS))
        for p in [shown] if isinstance(shown, str) else shown:
            assert steps.items(s, p), (s["id"], p)


def test_names_match_the_script_and_the_templates():
    for name in ("abstract-audit-logs", "abstract-audit-logs-sub", "abstract-org-audit-sink", "abstract-pubsub-reader"):
        assert name in SCRIPT, name
    sinks = [r for r in runs() if "logging sinks create" in r]
    assert sinks and all(" abstract-org-audit-sink " in r for r in sinks)
    assert not any("abstract-audit-sink " in r for r in runs())


def test_the_subscription_is_made_as_the_script_makes_it():
    sub = next(r for r in runs() if "subscriptions create abstract-audit-logs-sub" in r)
    for flag in ("--ack-deadline=60", "--message-retention-duration=7d", "--expiration-period=never",
                 "--min-retry-delay=10s", "--max-retry-delay=600s"):
        assert flag in sub and flag.split("=")[0] in SCRIPT, flag


def _filters(audit):
    """The filters the guide hands out for one audit level, on the command line and in the console."""
    out = set()
    for where, it in steps.lines(DOC):
        if not where.startswith("gcp step sink "):
            continue
        if it.get("when", {}).get("audit") not in (audit, None):
            continue
        if "run" in it and "--log-filter=" in it["run"]:
            out.add(re.search(r"--log-filter='(.*)'$", it["run"]).group(1))
        if "paste" in it and "cloudaudit" in it["paste"]:
            out.add(it["paste"])
    return out


def _dropped(f, *services):
    r = subprocess.run(["python3", str(ROUTES), f, *services], capture_output=True, text=True, check=True)
    return r.stdout.split()


def test_each_audit_level_has_one_filter_on_every_path_and_it_routes_what_that_level_turns_on():
    identity = ["bigquery.googleapis.com", "storage.googleapis.com", "cloudkms.googleapis.com",
                "iamcredentials.googleapis.com", "sts.googleapis.com"]
    admin, rec, everything = (_filters(a) for a in ("admin", "recommended", "everything"))
    assert len(admin) == len(rec) == len(everything) == 1, (admin, rec, everything)
    assert _dropped(next(iter(admin)), *identity) == identity                    # no Data Access at all
    assert _dropped(next(iter(rec)), *identity) == []                           # every recommended service
    assert _dropped(next(iter(rec)), "compute.googleapis.com") == ["compute.googleapis.com"]
    assert _dropped(next(iter(everything)), "compute.googleapis.com", *identity) == []
    # The recommended services are the script's own default, iam routed as the iamcredentials its events carry.
    default = re.search(r'^DA_DEFAULT_SERVICES="([^"]+)"', SCRIPT, re.M).group(1).split(",")
    assert {s.replace("iam.googleapis.com", "iamcredentials.googleapis.com") for s in default} == set(identity)


def test_data_access_is_never_changed_with_a_whole_policy_write():
    s = step("data-access")
    text = yaml.safe_dump(s)
    assert "replaces the whole policy" in " ".join(text.split())   # says why it is not used
    assert not any("set-iam-policy" in it.get("run", "") for p in steps.PATHS for it in s.get(p, []))
    assert any(it.get("run") == "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 6" for it in s["cli"])


def test_the_probe_never_reads_abstracts_subscription_and_decodes_what_it_reads():
    pulls = [r for r in runs() if "subscriptions pull" in r]
    assert pulls and all("pull abstract-probe " in r for r in pulls)
    assert all("decode(base64)" in r for r in pulls)    # message data arrives base64-encoded


def test_the_key_never_goes_through_terraform_and_is_written_private():
    keys = [r for r in runs() if "keys create" in r]
    assert keys and all(r.startswith("(umask 077 && ") for r in keys)
    im = yaml.safe_dump(step("im-deploy"))
    assert "keys create" not in im


def test_infrastructure_manager_deploys_from_a_pinned_tag_with_an_inputs_file_never_a_local_folder():
    im = [r for r in runs() if r.startswith("gcloud infra-manager") and (" apply " in r or "previews create" in r)]
    assert im
    for r in im:
        assert "--git-source-ref=RELEASE_TAG" in r and "--inputs-file=" in r and "--local-source" not in r, r
        assert "--service-account=projects/LOGGING_PROJECT_ID/serviceAccounts/infra-manager-abstract@" in r


def test_deployment_manager_is_named_only_as_not_offered():
    flat = " ".join(DOC["intro"].split())
    assert "Deployment Manager is not offered" in flat
    assert "deployment-manager" not in " ".join(runs())


def test_the_roles_shown_are_the_ones_the_script_grants():
    m = steps.matrix()
    shown = {(r["set"], r["role"]) for s in DOC["steps"] for r in steps.roles_for(s, m)}
    every = {(r["set"], r["role"]) for r in m["roles"]}
    assert shown == every, every - shown


def test_the_page_is_generated_from_the_guide():
    page = (REPO / "docs" / "public" / "gcp" / "STEP-BY-STEP.md").read_text(encoding="utf-8")
    assert page == steps.render(DOC)


def test_every_screenshot_is_used_and_every_one_used_exists():
    folder = REPO / "app" / "web" / "public" / "guide" / "gcp"
    used = {it["shot"] for _, it in steps.lines(DOC) if "shot" in it}
    have = {p.name for p in folder.iterdir()}
    assert used == have, (used ^ have)
    assert all(n.endswith(".webp") for n in have)
