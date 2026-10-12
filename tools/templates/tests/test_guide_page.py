"""docs/public/<cloud>/GUIDE.md: the guide data rendered as one page a customer can follow."""
from pathlib import Path

from tools.templates import generate, guide_page, guides
from tools.templates.model import load_all, load_template

REPO = Path(__file__).resolve().parents[3]

GUIDE = {
    "cloud": "aws", "title": "Set up AWS", "intro": "Three things land in your account.", "start": "where",
    "before": [{"stage": "assess", "who": "Cloud admin", "where": "CloudShell", "do": "Take stock.",
                "commands": "bash discover.sh"}],
    "after": [{"stage": "cleanup", "who": "Cloud admin", "where": "AWS console", "do": "Delete the stack."}],
    "questions": [{"id": "where", "ask": "Where are your logs?", "options": [
        {"label": "In S3", "help": "Already landing.", "next": "plan:bucket"},
        {"label": "Elsewhere", "next": "more"}]},
        {"id": "more", "ask": "Which service?", "options": [{"label": "Kinesis", "next": "plan:bucket"}]}],
    "plans": [{"id": "bucket", "title": "Read an existing bucket, with a role", "fits": "Logs are in S3.",
               "why": "Nothing changes.", "ruled_out": ["A new bucket: you have one."],
               "steps": [{"stage": "source", "who": "Cloud admin", "where": "AWS console", "do": "Launch it.",
                          "template": "aws-source-fixture-bucket", "set": {"NamePrefix": "abstract"},
                          "verify": "CREATE_COMPLETE.", "optional": True, "note": "Skip if done."}]}],
    "advanced": [{"template": "aws-source-fixture-bucket", "why": "A support stack."}],
    "gaps": ["Firehose has no template yet."],
}


def _page(tree):
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    return guide_page.render(GUIDE, {t.id: t})


def test_questions_link_to_the_next_question_or_plan(tree):
    page = _page(tree)
    assert "## Where are your logs?" in page
    assert "**In S3**" in page and "Already landing." in page
    assert "[Read an existing bucket, with a role](#read-an-existing-bucket-with-a-role)" in page
    assert "[Which service?](#which-service)" in page


def test_a_plan_is_numbered_steps_from_check_to_clean_up(tree):
    page = _page(tree)
    plan = page.split("## Read an existing bucket, with a role", 1)[1]
    first, second, third = (plan.index(f"\n{n}. ") for n in (1, 2, 3))
    assert first < second < third
    assert "Check first" in plan[first:second] and "bash discover.sh" in plan[first:second]
    assert "Optional" in plan[second:third] and "Skip if done." in plan[second:third]
    assert "`NamePrefix` = `abstract`" in plan[second:third]
    assert "Clean up" in plan[third:]
    assert "**Not chosen:** A new bucket: you have one." in plan


def test_template_links_point_at_the_public_mirror(tree):
    assert "(https://github.com/IamABS3C/abstract-cloud-templates/tree/main/templates/aws/aws-source-fixture-bucket)" in _page(tree)


def test_advanced_and_gaps_are_listed(tree):
    page = _page(tree)
    assert "## Other templates" in page and "A support stack." in page
    assert "## Not covered yet" in page and "Firehose has no template yet." in page


def test_the_slug_matches_github():
    assert guide_page.slug("Send CloudTrail from every account in your organization") == \
        "send-cloudtrail-from-every-account-in-your-organization"
    assert guide_page.slug("Abstract to Sentinel: app created by Graph") == "abstract-to-sentinel-app-created-by-graph"


def test_every_real_guide_renders_and_links_every_plan():
    templates = {t.id: t for t in load_all(REPO / "templates")}
    for cloud, g in guides.load_all(REPO / "tools" / "guides").items():
        page = guide_page.render(g, templates)
        for p in g["plans"]:
            assert f"## {p['title']}" in page and f"(#{guide_page.slug(p['title'])})" in page, (cloud, p["id"])


def test_generate_writes_the_guide_pages():
    assert all(not c.startswith("docs/") for c in generate.run(REPO / "templates", check=True)), \
        "a GUIDE.md is stale: run python -m tools.templates generate"
    for cloud in ("aws", "azure", "gcp"):
        assert (REPO / "docs" / "public" / cloud / "GUIDE.md").is_file()


def test_a_guide_with_a_walkthrough_opens_it_in_cloud_shell(tree):
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    page = guide_page.render({**GUIDE, "walkthrough": "tools/gcp-guided-setup/WALKTHROUGH.md"}, {t.id: t})
    assert ("cloudshell_workspace=tools/gcp-guided-setup&cloudshell_tutorial=WALKTHROUGH.md") in page
    assert "Open in Cloud Shell" not in _page(tree)


def test_the_answers_that_lead_to_each_plan_are_found():
    assert guide_page.plan_path(GUIDE, "bucket") == [0]
    other = {**GUIDE, "plans": GUIDE["plans"] + [{**GUIDE["plans"][0], "id": "nowhere"}]}
    assert guide_page.plan_path(other, "nowhere") is None


def test_each_plan_links_to_the_same_plan_in_the_app(tree):
    from tools.templates import links
    page = _page(tree)
    assert f"({links.APP_URL}/setup/aws?a=0)" in page
    assert "share this link" in page.lower()


def test_every_real_plan_has_a_working_app_link():
    from tools.templates import links
    templates = {t.id: t for t in load_all(REPO / "templates")}
    for cloud, g in guides.load_all(REPO / "tools" / "guides").items():
        page = guide_page.render(g, templates)
        for p in g["plans"]:
            path = guide_page.plan_path(g, p["id"])
            assert path is not None, (cloud, p["id"])
            assert f"{links.APP_URL}/setup/{cloud}?a={'.'.join(map(str, path))}" in page, (cloud, p["id"])


def test_a_warning_and_the_abstract_form_show_at_the_step(tree):
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    g = {**GUIDE, "plans": [{**GUIDE["plans"][0], "steps": [{**GUIDE["plans"][0]["steps"][0],
        "warning": "Replaces the bucket's notification settings.",
        "abstract": {"integration": "AWS S3 SQS Source", "fields": [{"field": "Role ARN", "value": "RoleArn output"}]}}]}]}
    page = guide_page.render(guides.validate(g), {t.id: t})
    assert "**This changes:** Replaces the bucket's notification settings." in page
    assert "In Abstract, add the **AWS S3 SQS Source** integration" in page
    assert "   - **Role ARN:** RoleArn output" in page


def test_a_console_name_ending_in_integration_is_not_doubled(tree):
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    g = {**GUIDE, "plans": [{**GUIDE["plans"][0], "steps": [{**GUIDE["plans"][0]["steps"][0],
        "abstract": {"integration": "Google Workspace Audit Log Integration", "fields": [{"field": "Admin Email", "value": "your admin"}]}}]}]}
    page = guide_page.render(guides.validate(g), {t.id: t})
    assert "add the **Google Workspace Audit Log Integration** and fill in:" in page
    assert "Integration** integration" not in page


def test_a_placeholder_in_step_prose_survives_markdown(tree):
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    g = {**GUIDE, "plans": [{**GUIDE["plans"][0], "steps": [{**GUIDE["plans"][0]["steps"][0],
        "verify": "gcloud scc notifications list --organization=<org-id> shows it."}]}]}
    page = guide_page.render(guides.validate(g), {t.id: t})
    assert "--organization=&lt;org-id> shows it." in page
    assert "<org-id>" not in page


def test_a_step_lists_its_google_documentation_by_title(tree):
    from tools.templates import references
    idx = references.index()
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    g = {**GUIDE, "plans": [{**GUIDE["plans"][0], "steps": [{**GUIDE["plans"][0]["steps"][0],
        "docs": ["pubsub-pull", "link-billing"]}]}]}
    page = guide_page.render(guides.validate(g), {t.id: t})
    step = page.split("\n2. ", 1)[1].split("\n3. ", 1)[0]
    pull, billing = idx["pubsub-pull"], idx["link-billing"]
    # A title can hold a comma ("Enable, disable, or change billing ..."), so links are not comma-separated.
    assert (f"   Google documentation: [{pull['title']}]({pull['url']}) · [{billing['title']}]({billing['url']})"
            in step)
    assert "Google documentation" not in page.split("\n2. ", 1)[0].split("\n1. ", 1)[1], "a step without docs gets no line"


def test_every_gcp_guide_step_shows_its_documentation():
    templates = {t.id: t for t in load_all(REPO / "templates")}
    g = guides.load(REPO / "tools" / "guides" / "gcp.yml")
    page = guide_page.render(g, templates)
    for p in g["plans"]:
        plan = page.split(f"## {p['title']}", 1)[1].split("\n## ", 1)[0]
        steps = plan.split("\n**Fits when:**", 1)[1]
        numbered = [chunk for chunk in __import__("re").split(r"\n\d+\. \*\*", steps)[1:]]
        assert len(numbered) == len(guides.resolve(g, p)), p["id"]
        assert all("Google documentation: [" in chunk for chunk in numbered), p["id"]
