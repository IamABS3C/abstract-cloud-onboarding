"""Every command a Google Cloud page hands out must survive the copy, and must not change what is not ours.

Measured in a real Cloud Shell run (2026-10-12): the tutorial pane's copy-to-terminal joins a block's lines with
"; ", so `# Check if logging is enabled ...` followed by a gcloud line arrived as one comment and the command never
ran; a line ending in a backslash would arrive as "\\; ". The pane also re-wraps long lines for display with its
own " \\" breaks. So in the tutorials and the walkthrough each fenced block holds exactly one command, on one line,
with no comment, and the words around it say what it does. A temporary Cloud Shell has no default project, so a
gcloud command on project resources names its scope. Onboarding pages never hand out commands that create or change
customer infrastructure outside the Abstract log pipeline (Cloud IDS endpoints, packet mirroring, load balancer,
firewall, DNS or VPC flow logging): they check read-only and link Google's page for the owner of that network.
"""
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
TUTORIALS = sorted((REPO / "templates" / "gcp").glob("*/TUTORIAL.md"))
WALKTHROUGH = REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md"
PAGES = [*TUTORIALS, WALKTHROUGH]
PUBLIC = sorted((REPO / "docs" / "public" / "gcp").glob("*.md"))
GUIDE = REPO / "tools" / "guides" / "gcp.yml"
FENCE = re.compile(r"^```(\w*)[^\n]*\n(.*?)^```", re.M | re.S)
SHELL = {"", "bash", "sh", "shell", "zsh"}

# gcloud groups whose commands act on resources that live in a project, a folder, an organization or a billing account.
SCOPED = re.compile(r"^\s*gcloud\s+(?:alpha\s+|beta\s+)?(compute|dns|ids|pubsub|logging|iam|services|scc|asset|network-management)\b")
SCOPE_FLAG = re.compile(r"--(project|organization|folder|billing-account)\b|--iam-account=|--consumer=projects/|\bprojects/[^/\s]+/")
# Read without a scope on purpose: predefined roles are global, not in any project.
SCOPE_FREE = re.compile(r"^\s*gcloud\s+iam\s+roles\s+describe\s+roles/")

# Changes to customer infrastructure outside the Abstract pipeline (topic, subscription, sink, reader account and key,
# the audit settings script step 6 manages, the alerts script step 8 manages). Found in the pages on 2026-10-12.
OUTSIDE = [
    r"gcloud\s+ids\s+endpoints\s+(create|update|delete)",
    r"gcloud\s+compute\s+packet-mirrorings\s+(create|update)",
    r"gcloud\s+compute\s+backend-services\s+update\b.*--(enable-logging|logging-sample-rate)",
    r"gcloud\s+compute\s+firewall-rules\s+(create|update)\b.*--enable-logging",
    r"gcloud\s+compute\s+firewall-policies\s+rules\s+(create|update)\b.*--enable-logging",
    r"gcloud\s+compute\s+networks\s+subnets\s+update\b.*--enable-flow-logs",
    r"gcloud\s+network-management\s+vpc-flow-logs-configs\s+(create|update)",
    r"gcloud\s+dns\s+policies\s+(create|update)\b.*--enable-logging",
    r"gcloud\s+dns\s+managed-zones\s+update\b.*--log-dns-queries",
    r"gcloud\s+compute\s+security-policies\s+(create|update)",
    r"gcloud\s+services\s+enable\b.*\b(securitycenter|ids)\.googleapis\.com",
]
REGION = re.compile(r"\b(?:us|europe|asia|northamerica|southamerica|australia|me|africa)-[a-z]+\d+(?:-[a-z])?\b")
ANGLE = re.compile(r"<[A-Za-z][\w .-]*>")


def _blocks(paths, join=False):
    """(where, block) for each shell block. join=True reads a continued command as one line (the docs pages,
    which are read, not pasted from the tutorial pane, may still wrap a command)."""
    for p in paths:
        text = p.read_text(encoding="utf-8")
        for m in FENCE.finditer(text):
            if m.group(1) in SHELL:
                block = re.sub(r"\\\n\s*", " ", m.group(2)) if join else m.group(2)
                yield f"{p.relative_to(REPO)}:{text[:m.start()].count(chr(10)) + 1}", block


def _guide_commands():
    g = yaml.safe_load(GUIDE.read_text(encoding="utf-8"))
    steps = [*g.get("before", []), *g.get("after", []), *(s for p in g.get("plans", []) for s in p["steps"])]
    for i, s in enumerate(steps):
        if s.get("commands"):
            yield f"gcp.yml card {i} ({s.get('template') or s['do'][:40]})", s["commands"]


def _lines(blocks):
    for where, block in blocks:
        for line in block.splitlines():
            if line.strip():
                yield where, line


def test_no_comment_lines_in_command_blocks():
    found = [(w, l) for w, l in _lines([*_blocks(PAGES), *_guide_commands()]) if l.lstrip().startswith("#")]
    assert found == [], f"{len(found)} comment line(s): {found[:10]}"


def test_no_line_continuations_in_command_blocks():
    found = [(w, l) for w, l in _lines([*_blocks(PAGES), *_guide_commands()]) if l.rstrip().endswith("\\")]
    assert found == [], f"{len(found)} continuation(s): {found[:10]}"


def test_each_tutorial_and_walkthrough_block_is_one_command():
    found = [(w, b) for w, b in _blocks(PAGES) if len([l for l in b.splitlines() if l.strip()]) != 1]
    assert found == [], f"{len(found)} block(s) with other than one command: {[w for w, _ in found][:20]}"


def test_gcloud_commands_on_scoped_resources_name_their_scope():
    found = [(w, l.strip()) for w, l in _lines([*_blocks(PAGES), *_guide_commands(), *_blocks(PUBLIC, join=True)])
             if SCOPED.match(l) and not SCOPE_FLAG.search(l) and not SCOPE_FREE.match(l)]
    assert found == [], f"{len(found)} without --project/--organization/--folder/--billing-account: {found[:10]}"


def test_no_angle_bracket_placeholders_in_commands():
    # A shell reads <log-project-id> as a redirection from a file of that name.
    found = [(w, l.strip()) for w, l in _lines([*_blocks(PAGES), *_guide_commands()]) if ANGLE.search(l)]
    assert found == [], f"{len(found)}: {found[:10]}"


def test_no_hard_coded_region_or_zone_in_commands():
    found = [(w, l.strip()) for w, l in _lines([*_blocks(PAGES), *_guide_commands()]) if REGION.search(l)]
    assert found == [], found


@pytest.mark.parametrize("pattern", OUTSIDE)
def test_no_page_changes_infrastructure_outside_the_pipeline(pattern):
    # Not docs/public/gcp: FILTERS.md's "Where each source is turned on" names Google's commands as reference facts,
    # for the team that owns a network; no onboarding page hands them out.
    texts = [*PAGES, GUIDE, *(REPO / "templates" / "gcp").glob("*/README.md"),
             *(REPO / "templates" / "gcp").glob("*/template.yml")]
    # One logical command per line: continuations joined first, so a pattern never spans two commands.
    found = [f"{p.relative_to(REPO)}: {line.strip()[:120]}" for p in texts
             for line in re.sub(r"\\\n\s*", " ", p.read_text(encoding="utf-8")).splitlines() if re.search(pattern, line)]
    assert found == [], found


# The question "is this per project, or can it be set for the organization?" has one answer, kept in FILTERS.md. Every
# row was checked on 2026-10-12 against the Google page it links; the wording "Google's documentation describes no
# organization-level switch" is deliberate: absence from a page is not proof there is none.
def test_where_each_source_is_turned_on_is_answered_with_the_checked_facts():
    text = (REPO / "docs" / "public" / "gcp" / "FILTERS.md").read_text(encoding="utf-8")
    sec = text[text.index("## Where each source is turned on"):].split("\n## ", 1)[0]
    flat = " ".join(sec.split())
    for row, fact in [("Admin Activity, System Event and Policy Denied audit logs", "Always on"),
                      ("Data Access audit logs", "At the organization, a folder or a project"),
                      ("VPC Flow Logs", "You can enable VPC Flow Logs at the organization and project levels"),
                      ("VPC Flow Logs", "each project is billed separately"),
                      ("Firewall logs", "not possible on goto_next rules"),
                      ("Cloud DNS query logs", "Google's documentation describes no organization-level switch"),
                      ("Cloud DNS query logs", "host project"),
                      ("Load balancer and Cloud Armor logs", "You enable or disable logging for each backend service"),
                      ("Cloud IDS threat logs", "any zone in its region")]:
        line = next((l for l in sec.splitlines() if l.startswith(f"| {row} |")), "")
        assert fact in line, (row, fact)
    assert "includeChildren, routes every project in the organization" in flat
    assert "keeps only Cloud Audit Logs today" in flat and "billed by Google and discarded" in flat
    assert "per endpoint-hour" not in flat                     # pricing is not on the page checked: no numbers
    tut = (REPO / "templates" / "gcp" / "gcp-source-network-threat-logs" / "TUTORIAL.md").read_text(encoding="utf-8")
    assert "FILTERS.md#where-each-source-is-turned-on" in tut
