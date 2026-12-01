"""The guide gate: a guide can only lead somewhere real, and every template is reachable from one."""
import copy
from pathlib import Path

import pytest
import yaml

from tools.templates import guides
from tools.templates.model import load_all

FIXTURES = Path(__file__).parent / "fixtures" / "templates"
REPO = Path(__file__).resolve().parents[3]

GOOD = {
    "cloud": "gcp",
    "title": "Set up the fixture",
    "intro": "What you will end up with.",
    "start": "where",
    "before": [{"stage": "assess", "who": "Cloud admin", "where": "Cloud Shell", "do": "Check what you have.",
                "docs": ["cloud-shell-open-in"]}],
    "after": [{"stage": "cleanup", "who": "Cloud admin", "where": "Cloud Shell", "do": "Remove it.",
               "docs": ["cloud-shell-download"]}],
    "questions": [
        {"id": "where", "ask": "Where are the logs?", "options": [
            {"label": "In a topic", "next": "plan:topic"},
            {"label": "Nowhere yet", "next": "how-many"}]},
        {"id": "how-many", "ask": "How many?", "options": [{"label": "One", "next": "plan:topic"}]},
    ],
    "plans": [{
        "id": "topic", "title": "One topic", "fits": "You have one topic.", "why": "Fewest parts.",
        "ruled_out": ["Two topics: you have one."],
        "steps": [
            {"stage": "source", "who": "Abstract admin", "where": "Abstract console", "do": "Start the integration.",
             "gives": ["ProjectId"], "docs": ["create-project"]},
            {"stage": "source", "who": "Cloud admin", "where": "Cloud Shell", "do": "Deploy it.",
             "template": "gcp-source-fixture-topic", "needs": ["ProjectId"], "gives": ["SubscriptionId"],
             "docs": ["route-to-pubsub", "pubsub-create-subscription"]},
            {"stage": "verify", "who": "Abstract admin", "where": "Abstract console", "do": "Paste and check.",
             "needs": ["SubscriptionId"], "docs": ["route-to-pubsub-view"]},
        ]}],
    "advanced": [],
    "gaps": [],
}


def _templates():
    return {t.id: t for t in load_all(FIXTURES)}


def _gcp_only(ts):
    return {k: v for k, v in ts.items() if v.cloud == "gcp"}


def test_a_good_guide_has_no_problems():
    assert guides.problems(guides.validate(copy.deepcopy(GOOD)), _gcp_only(_templates())) == []


def test_resolve_wraps_each_plan_in_before_and_after():
    steps = guides.resolve(GOOD, GOOD["plans"][0])
    assert [s["stage"] for s in steps] == ["assess", "source", "source", "verify", "cleanup"]


@pytest.mark.parametrize("mutate,expect", [
    (lambda g: g["questions"][0]["options"].append({"label": "x", "next": "nowhere"}), "names no question or plan: nowhere"),
    (lambda g: g["questions"][0]["options"].append({"label": "x", "next": "plan:missing"}), "names no question or plan: plan:missing"),
    (lambda g: g["questions"].append({"id": "orphan", "ask": "Never asked?", "options": [{"label": "a", "next": "plan:topic"}]}), "question orphan is never reached"),
    (lambda g: g["plans"][0]["steps"][1].update(template="gcp-source-nope"), "unknown template gcp-source-nope"),
    (lambda g: g["plans"][0]["steps"][1].update(set={"NoSuchParam": "x"}), "sets NoSuchParam, which gcp-source-fixture-topic does not have"),
    (lambda g: g["plans"][0]["steps"][1].update(needs=["Unseen"]), "needs Unseen, which no earlier step gives"),
    (lambda g: g.update(after=[]), "plan topic has no cleanup step"),
    (lambda g: g.update(before=[]), "plan topic has no assess step"),
    (lambda g: g["plans"][0]["steps"].pop(), "plan topic has no verify step"),
    (lambda g: g.update(after=[g["after"][0], {"stage": "verify", "who": "Admin", "where": "Console", "do": "Check."}]),
     "plan topic step 6 (verify) comes after a clean-up step"),
    (lambda g: g.update(before=[g["after"][0], *g["before"]]), "plan topic step 2 (assess) comes after a clean-up step"),
])
def test_each_broken_guide_is_named(mutate, expect):
    g = copy.deepcopy(GOOD)
    mutate(g)
    problems = guides.problems(guides.validate(g), _gcp_only(_templates()))
    assert any(expect in p for p in problems), problems


@pytest.mark.parametrize("mutate,expect", [
    (lambda g: g["before"][0].pop("docs"), "before step 1 has no Google documentation (docs)"),
    (lambda g: g["after"][0].pop("docs"), "after step 1 has no Google documentation (docs)"),
    (lambda g: g["plans"][0]["steps"][1].pop("docs"), "plan topic own step 2 has no Google documentation (docs)"),
    (lambda g: g["plans"][0]["steps"][1].update(docs=["no-such-page"]), "unknown documentation id no-such-page"),
    (lambda g: g["plans"][0]["steps"][1].update(docs=["route-to-pubsub", "sink-writer-identity"]), "the same title"),
])
def test_every_gcp_step_links_known_google_documentation(mutate, expect):
    g = copy.deepcopy(GOOD)
    mutate(g)
    problems = guides.problems(guides.validate(g), _gcp_only(_templates()))
    assert any(expect in p for p in problems), problems


def test_aws_and_azure_steps_may_have_no_docs_yet_but_any_id_they_give_must_exist():
    g = copy.deepcopy(GOOD) | {"cloud": "aws"}
    for s in [*g["before"], *g["after"], *g["plans"][0]["steps"]]:
        s.pop("docs")
    assert not any("documentation" in p for p in guides.problems(guides.validate(g), _gcp_only(_templates())))
    g["before"][0]["docs"] = ["no-such-page"]
    assert any("unknown documentation id no-such-page" in p for p in guides.problems(g, _gcp_only(_templates())))


def test_schema_rejects_an_empty_docs_list():
    g = copy.deepcopy(GOOD)
    g["before"][0]["docs"] = []
    with pytest.raises(guides.GuideError):
        guides.validate(g)


def test_a_plan_no_answer_reaches_is_named():
    g = copy.deepcopy(GOOD)
    g["plans"].append(copy.deepcopy(g["plans"][0]) | {"id": "lonely"})
    assert any("plan lonely is never reached" in p for p in guides.problems(g, _gcp_only(_templates())))


def test_a_set_value_must_be_allowed(tmp_path):
    ts = _gcp_only(_templates())
    t = ts["gcp-source-fixture-topic"]
    p = t.parameters[0]
    t.raw["parameters"] = [{**t.raw["parameters"][0], "allowed": ["a", "b"]}]
    g = copy.deepcopy(GOOD)
    g["plans"][0]["steps"][1]["set"] = {p.name: "z"}
    assert any(f"sets {p.name} to 'z'" in x for x in guides.problems(g, ts))


def test_a_template_in_no_plan_is_named_unless_listed_as_advanced():
    ts = _templates()
    gcp = _gcp_only(ts)
    assert guides.unreached({"gcp": GOOD}, gcp) == []
    extra = {**gcp, "azure-source-fixture-hub": ts["azure-source-fixture-hub"]}
    assert guides.unreached({"gcp": GOOD, "azure": {"cloud": "azure", "plans": [], "advanced": []}}, extra) == ["azure-source-fixture-hub"]
    adv = {"cloud": "azure", "plans": [], "advanced": [{"template": "azure-source-fixture-hub", "why": "rarely needed"}]}
    assert guides.unreached({"gcp": GOOD, "azure": adv}, extra) == []


def test_schema_rejects_an_unknown_stage():
    g = copy.deepcopy(GOOD)
    g["before"][0]["stage"] = "deploy"
    with pytest.raises(guides.GuideError):
        guides.validate(g)


def test_the_real_guides_are_sound():
    """Every shipped guide passes the gate, and together they reach every template."""
    templates = {t.id: t for t in load_all(REPO / "templates")}
    shipped = guides.load_all(REPO / "tools" / "guides")
    for cloud, g in shipped.items():
        mine = {k: v for k, v in templates.items() if v.cloud == cloud}
        assert guides.problems(g, mine) == [], cloud
    assert guides.unreached(shipped, templates) == []


def test_a_step_can_be_optional_and_must_say_when_to_skip():
    g = copy.deepcopy(GOOD)
    g["plans"][0]["steps"][1]["optional"] = True
    assert any("optional but has no note saying when to skip it" in p
               for p in guides.problems(guides.validate(g), _gcp_only(_templates())))
    g["plans"][0]["steps"][1]["note"] = "Skip unless you need the fixture topic."
    assert guides.problems(guides.validate(g), _gcp_only(_templates())) == []


def _never_overwrites_bucket_notifications(guide):
    """A bucket has one notification configuration and every write replaces all of it, so a guide
    step that deploys the shared-bucket template must leave the bucket to its owner."""
    steps = [s for p in guide["plans"] for s in guides.resolve(guide, p)
             if s.get("template") == "aws-source-existing-bucket-queues"]
    return bool(steps) and all((s.get("set") or {}).get("manage_bucket_notification") is False for s in steps)


def test_the_aws_guide_never_overwrites_a_bucket_s_notifications():
    assert _never_overwrites_bucket_notifications(guides.load(REPO / "tools" / "guides" / "aws.yml"))


def test_azure_policy_clean_up_deletes_the_setting_the_policy_creates():
    # The Activity Log policy names its subscription setting itself; abstract-logstream is the
    # resource-level name, and deleting that at subscription scope finds nothing.
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    plan = next(p for p in g["plans"] if p["id"] == "all-subscriptions")
    clean = next(s for s in plan["steps"] if s["stage"] == "cleanup")
    bicep = (REPO / "templates" / "azure" / "azure-source-all-logs-management-group-policy" / "main.bicep").read_text()
    assert "defaultValue: 'abstract-activity-logs'" in bicep
    assert "subscription delete --name abstract-activity-logs" in clean["commands"]
    assert "subscription delete --name abstract-logstream" not in clean["commands"]


def test_azure_policy_plan_grants_and_remediates_after_enforcing():
    # Assigning the Policy reaches only resources created or changed later: without the grant and a
    # remediation task, existing subscriptions send nothing while every check before it looks green.
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    plan = next(p for p in g["plans"] if p["id"] == "all-subscriptions")
    cmds = [s.get("commands", "") for s in plan["steps"]]

    def first(text):
        return next(i for i, c in enumerate(cmds) if text in c)
    assert first("-a Grant") < first('"DeployIfNotExists"') < first("-a Remediate")
    assert "az policy remediation list" in cmds[first("-a Remediate")]
    script = (REPO / "templates" / "azure" / "azure-source-all-logs-management-group-policy" / "scripts"
              / "deploy-log-streams.sh").read_text()
    assert "Grant|grant)" in script and "Remediate|remediate)" in script
    foundation = next(s for s in plan["steps"] if s.get("template") == "azure-foundation-event-hub")
    assert 'hubSources=["activity","entra","resource"]' in foundation["commands"]


def test_azure_policy_plans_pick_or_create_the_management_group_first():
    # Every Policy template is assigned at a management group, so the plan has to name one (or make
    # one) before the Policy step needs it, and undo what it recorded only at the very end.
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    for plan_id, folder in (("all-subscriptions", "azure-source-all-logs-management-group-policy"),
                            ("access-policy", "azure-access-app-registration-management-group-policy")):
        steps = next(p for p in g["plans"] if p["id"] == plan_id)["steps"]
        mg = next(i for i, s in enumerate(steps) if "ManagementGroup" in s.get("gives", []))
        policy = next(i for i, s in enumerate(steps) if s.get("template") == folder)
        assert mg < policy and "ManagementGroup" in steps[policy]["needs"], plan_id
        assert f"templates/azure/{folder}" in steps[mg]["commands"]
        assert "access MgCreate" in steps[mg]["commands"] and "access MgAddSub" in steps[mg]["commands"]
        assert "access Revoke" in steps[-1]["commands"] and "--keep-groups" not in steps[-1]["commands"], plan_id


def test_azure_entra_steps_grant_root_rights_only_for_the_deploy():
    # A tenant-scope deploy fails validation without deployments/* at "/"; the guide grants it just
    # before the deploy and removes it straight after, leaving any management-group setup alone.
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    entra = [s for s in guides.located_steps(g) if s[1].get("template") == "azure-source-entra-id-logs-tenant"]
    assert entra
    for where, s in entra:
        c = s["commands"]
        assert c.index("access Grant --for entra") < c.index("--yes") < c.index("access Revoke --keep-groups"), where
        assert "deployments/validate/action" in s["do"] and "Entra admin center" in s["do"], where


def test_every_azure_step_says_how_to_check_it():
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    missing = [f"{p['id']} step {i}" for p in g["plans"] for i, s in enumerate(guides.resolve(g, p), 1)
               if not s.get("verify")]
    assert missing == []


def test_no_guide_clones_a_url_the_publish_gate_reads_as_another_repo():
    # A clone URL ending in .git names repo "abstract-cloud-templates.git", which the mirror's link
    # gate refuses; this broke the release build twice. Clone the plain repo URL instead.
    for f in (REPO / "tools" / "guides").glob("*.yml"):
        assert "abstract-cloud-templates.git" not in f.read_text(), f.name


SECRET_PRINTERS = ("--query password", "primaryConnectionString", "secondaryConnectionString", "secret show",
                   "keys list", "listCallbackUrl")


def test_no_azure_step_prints_a_secret():
    # A client secret or a SAS connection string printed to a terminal outlives the step in shell
    # history and transcripts. Secrets go to Key Vault or are copied in the portal, never echoed.
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    found = [f"{p['id']} step {i}: {pat}" for p in g["plans"] for i, s in enumerate(guides.resolve(g, p), 1)
             for pat in SECRET_PRINTERS if pat in s.get("commands", "")]
    assert found == []
    out = (REPO / "templates" / "azure" / "azure-foundation-event-hub" / "main.bicep").read_text()
    assert "keys list" not in out


def test_azure_app_registration_plans_tag_before_onboarding():
    # Both paths skip a subscription without abstract-onboard=true and still exit 0.
    g = guides.load(REPO / "tools" / "guides" / "azure.yml")
    for pid, action in (("access-logic-app", "./deploy.sh onboard"), ("access-policy", "./deploy.sh remediate")):
        cmds = "\n".join(s.get("commands", "") for s in next(p for p in g["plans"] if p["id"] == pid)["steps"])
        assert cmds.index("--tags abstract-onboard=true") < cmds.index(action), pid
    policy = "\n".join(s.get("commands", "") for s in next(p for p in g["plans"] if p["id"] == "access-policy")["steps"])
    # the Policy assignment's own identity deploys the script, so it needs Owner before remediation
    assert policy.index("--role Owner") < policy.index("./deploy.sh remediate")
    assert any("not wired" in gap or "onboards a new subscription" in gap for gap in g["gaps"])


# ── Google Cloud: the guide's words match the cards it renders on ──────────────────────────────
import re  # noqa: E402

_BARE_STEP = re.compile(r"(?<![Ss]cript )(?<![Gg]uided )\b[Ss]teps? \d")


def _step_texts(guide):
    """Every prose field a reader sees on a card, with where it came from."""
    steps = [("before", s) for s in guide.get("before", [])] + [("after", s) for s in guide.get("after", [])]
    steps += [(f"plan {p['id']}", s) for p in guide["plans"] for s in p["steps"]]
    for where, s in steps:
        for key in ("do", "note", "verify", "warning"):
            if s.get(key):
                yield where, key, s[key]
        for f in (s.get("abstract") or {}).get("fields", []):
            yield where, "abstract", f["value"]


def _bare_step_numbers(guide):
    return [f"{where} {key}: {m.group(0)!r} in {text[:60]!r}"
            for where, key, text in _step_texts(guide) for m in _BARE_STEP.finditer(text)]


def test_the_gcp_guide_never_writes_a_bare_step_number():
    # Cards are numbered 1..N over the whole plan; the script's steps are 1..10. "Step 8" on card 14
    # sent readers to the wrong card, so every script step is called "script step N".
    assert _bare_step_numbers(guides.load(REPO / "tools" / "guides" / "gcp.yml")) == []


def test_the_bare_step_check_bites():
    g = copy.deepcopy(guides.load(REPO / "tools" / "guides" / "gcp.yml"))
    g["before"][0]["do"] = "Step 8 creates three alerts."
    g["plans"][1]["steps"][0]["verify"] = "Done in steps 3 to 5."
    assert len(_bare_step_numbers(g)) == 2


def test_every_gcp_step_says_how_to_check_it():
    g = guides.load(REPO / "tools" / "guides" / "gcp.yml")
    missing = [f"plan {p['id']} step {i}" for p in g["plans"] for i, s in enumerate(guides.resolve(g, p), 1)
               if not s.get("verify")]
    assert missing == []


# Kept by Abstract once their configuration runs the extended GCP Pub/Sub parser (lab 2026-10-19): planned, each
# with its note, no longer listed under "Not collected by Abstract yet".
EXTENDED_PARSER = {"gcp-source-security-command-center-findings", "gcp-source-asset-and-iam-changes",
                   "gcp-source-network-threat-logs"}
ORG_ONLY = {"gcp-source-security-command-center-findings", "gcp-source-asset-and-iam-changes",
            "gcp-source-network-threat-logs", "gcp-source-billing-account-logs", "gcp-archive-log-bucket",
            "gcp-foundation-data-access-audit-logs", "gcp-source-audit-logs-organization"}
# Plans where the reader chooses the scope inside the plan (a template per scope); their organization-only cards
# say so in their note.
CHOOSE_SCOPE = {"terraform", "infra-manager"}


def test_a_folder_or_project_plan_offers_nothing_wider_than_its_scope():
    g = guides.load(REPO / "tools" / "guides" / "gcp.yml")
    templates = {t.id: t for t in load_all(REPO / "templates") if t.cloud == "gcp"}
    # The list is the templates' own scope, so a new organization template cannot slip past it.
    assert {k for k, t in templates.items() if t.raw.get("scope") in ("organization", "billing-account")} == ORG_ONLY
    # A template whose own scope parameter (scope, or the network template's sink_scope) takes folder and project
    # deploys at any scope, whatever its headline scope says.
    any_scope = {k for k, t in templates.items()
                 if any(p.name in ("scope", "sink_scope") and "folder" in str(p.description) and "project" in str(p.description)
                        for p in t.parameters)}
    assert any_scope == {"gcp-foundation-data-access-audit-logs", "gcp-source-network-threat-logs"}
    # Nothing is listed as not collected any more, and the three sources the extended parser keeps are planned.
    assert not g.get("not_collected")
    used_by = {p["id"]: {tid for s in guides.resolve(g, p) for tid in guides.step_templates(s)} for p in g["plans"]}
    assert EXTENDED_PARSER <= used_by["organization"]
    for plan in g["plans"]:
        used = used_by[plan["id"]]
        if plan["id"] == "organization":
            assert ORG_ONLY <= used
        elif plan["id"] in CHOOSE_SCOPE:
            # The reader may have chosen a folder or a project, so every organization-only card says so first. The
            # audit-log choice itself, the any-scope templates and the billing-account sink are not organization sinks.
            for s in guides.resolve(g, plan):
                if s.get("template") in ORG_ONLY - any_scope - {"gcp-source-billing-account-logs"}:
                    assert s["note"].startswith("Organization only"), (plan["id"], s["template"])
        else:
            # One organization sink filtered to the ticked projects is the one organization template allowed there.
            allowed = {"gcp-source-audit-logs-organization"} if plan["id"] == "projects-filtered" else set()
            assert not used & (ORG_ONLY - any_scope - allowed), (plan["id"], used & ORG_ONLY)
            # The network template, any-scope, is set to the plan's own scope.
            for s in guides.resolve(g, plan):
                if s.get("template") == "gcp-source-network-threat-logs":
                    assert s["set"]["sink_scope"] == ("folder" if plan["id"] == "folder" else "project"), plan["id"]


def test_the_gcp_key_leaves_cloud_shell_and_the_console_form_is_named():
    g = guides.load(REPO / "tools" / "guides" / "gcp.yml")
    org = guides.resolve(g, next(p for p in g["plans"] if p["id"] == "organization"))
    commands = "\n".join(s.get("commands", "") for s in org)
    assert "cloudshell download ~/abstract-keys/abstract-pubsub-key.json" in commands
    assert "&& cloudshell download ~/abstract-keys/abstract-workspace-key.json" in commands   # copied whole, so it must not fail without Workspace
    forms = {s["abstract"]["integration"]: [f["field"] for f in s["abstract"]["fields"]] for s in org if "abstract" in s}
    # The names and labels are the console's own (GET /v1/integrations/{id} on QA1, 2026-10-07).
    assert forms == {"GCP Pub/Sub Source": ["Project ID", "Subscription ID", "Credentials"],
                     "Google Workspace Audit Log Integration": ["Admin Email", "Credentials", "Application Name"]}


def test_the_first_gcp_step_moves_to_the_repository_root_before_any_script():
    # PR #49 review: the Cloud Shell button opens in tools/gcp-guided-setup; skipping the clone line left
    # the reader there, and ./tools/... was not found.
    # The first card ends at the sign-in since the 2026-10-12 page review (G14: a command that waits ends its block),
    # so its cd carries into the next card's scripts.
    g = guides.load(REPO / "tools" / "guides" / "gcp.yml")
    lines = [*g["before"][0]["commands"].splitlines(), *g["before"][1]["commands"].splitlines()]
    first_script = next(i for i, l in enumerate(lines) if l.startswith("./tools/"))
    assert 'cd "$(git rev-parse --show-toplevel)"' in lines[:first_script]


def test_a_template_not_for_customers_is_never_planned_listed_or_given_a_deploy_link():
    """The Sentinel content pack is the solution's build input (same content package, older version): no guide plan or
    advanced list may offer it, its README has no Deploy section, and no Deploy to Azure link is published for it."""
    from tools.templates import generate, links

    templates = {t.id: t for t in load_all(REPO / "templates")}
    pack = templates["azure-destination-sentinel-content-pack"]
    assert pack.raw.get("not_for_customers")
    assert links.azure_button(pack) is None
    assert "deploy_to_azure" not in links.public_links(pack)
    readme = generate._readme(pack)
    assert readme.splitlines()[4] == "> [!WARNING]"
    assert "## Deploy" not in readme and "deploytoazurebutton" not in readme and "./deploy.sh" not in readme
    # The shipped guides never deploy it, and a guide that did would be refused.
    shipped = guides.load_all(REPO / "tools" / "guides")
    azure = {k: v for k, v in templates.items() if v.cloud == "azure"}
    g = copy.deepcopy(shipped["azure"])
    step = next(s for p in g["plans"] for s in p["steps"] if s.get("template"))
    step["template"] = pack.id
    step.pop("set", None)
    assert any("is not for customers" in x for x in guides.problems(g, azure))
    g = copy.deepcopy(shipped["azure"])
    g["advanced"].append({"template": pack.id, "why": "rarely needed"})
    assert any("no guide may list it" in x for x in guides.problems(g, azure))
