"""The Google Cloud customer docs say what the guided script and the templates actually do.

Each test names the sign-off ledger item it holds (report-output/gcp-signoff-2026-10-11). The guide
(tools/guides/gcp.yml, rendered to docs/public/gcp/GUIDE.md), the Cloud Shell walkthrough and the
hand-written pages in docs/public/gcp are checked together, because a fix in one of them alone is how
they drifted apart.
"""
import re
from pathlib import Path

from tools.templates import guides

REPO = Path(__file__).resolve().parents[3]
GUIDE = REPO / "tools" / "guides" / "gcp.yml"
WALKTHROUGH = REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md"
DOCS = REPO / "docs" / "public" / "gcp"
ANSWERS = "~/.abstract-gcp-setup.env"
BACKUP_LINE = "ls ~/abstract-audit-config-backup-*.json 2>/dev/null && cloudshell download ~/abstract-audit-config-backup-*.json"
_FENCE = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.S)


def _guide():
    return guides.load(GUIDE)


def _steps(g):
    yield from g.get("before", [])
    yield from g.get("after", [])
    for p in g["plans"]:
        yield from p["steps"]


def _command_blocks():
    """Every block a reader copies whole: the guide's commands, and the bash fences on the pages."""
    for s in _steps(_guide()):
        if s.get("commands"):
            yield "tools/guides/gcp.yml", s["commands"]
    for f in [WALKTHROUGH, *sorted(DOCS.glob("*.md"))]:
        for m in _FENCE.finditer(f.read_text(encoding="utf-8")):
            yield str(f.relative_to(REPO)), m.group(1)


def _section(text: str, heading: str) -> str:
    start = text.index(f"## {heading}")
    end = text.find("\n## ", start + 3)
    return text[start:end if end != -1 else None]


def _closing(g):
    """The guided script's closing cards (script steps 8 to 10, the Abstract forms, the clean-up). Since the guide
    offers Terraform and Infrastructure Manager plans too (2026-10-20) they are no longer shared `after` steps for
    every plan, but cards each script plan repeats by alias; the organization plan holds them."""
    return next(p for p in g["plans"] if p["id"] == "organization")["steps"]


def _cleanup(g):
    return [s for s in _closing(g) if s["stage"] == "cleanup"]


# F10 ── one paste must never delete before the reader has read the list ─────────────────────────


def _mixes_dry_run_and_confirm(block: str) -> bool:
    lines = [l for l in block.splitlines() if "--remove" in l]
    return any("--confirm" in l for l in lines) and any("--confirm" not in l and "--project" not in l for l in lines)


def test_no_command_block_holds_both_the_clean_up_dry_run_and_the_confirm():
    found = [where for where, block in _command_blocks() if _mixes_dry_run_and_confirm(block)]
    assert found == []


def test_the_mix_check_bites():
    assert _mixes_dry_run_and_confirm("x --remove\nx --remove --confirm")
    assert not _mixes_dry_run_and_confirm("x --remove --confirm")
    assert not _mixes_dry_run_and_confirm("x --remove\nx --remove --project p")


def test_the_gcp_clean_up_is_a_dry_run_then_a_confirm_card():
    dry, confirm = _cleanup(_guide())
    assert "--remove" in dry["commands"] and "--confirm" not in dry["commands"]
    assert confirm["do"].startswith("When the list is right")
    assert "--remove --confirm" in confirm["commands"]


# F12 ── the clean-up check can be met, and says what to do with what it cannot remove ────────────


def test_the_clean_up_check_names_every_outcome_and_the_by_hand_lines():
    confirm = _cleanup(_guide())[-1]
    assert "removed, kept or by hand" in confirm["verify"]
    assert "act on each by-hand line" in confirm["verify"]


# The literal <answers-file> in a pasted command is a shell redirection from a file named answers-file.


def test_no_command_uses_the_answers_file_placeholder():
    found = [where for where, block in _command_blocks() if "<answers-file>" in block]
    assert found == []
    assert all(f"--state {ANSWERS}" in s["commands"] for s in _cleanup(_guide()))


# F15, F24, F26 ── a new session, signing in, and a run that may pause ─────────────────────────────


def test_the_walkthrough_says_where_a_new_session_starts():
    before = _section(WALKTHROUGH.read_text(encoding="utf-8"), "Before you start")
    assert "starts again at script step 1" in before
    assert f"--state {ANSWERS}" in before


def test_the_walkthrough_signs_in_before_its_first_command():
    text = WALKTHROUGH.read_text(encoding="utf-8")
    before = _section(text, "Before you start")
    assert "gcloud auth login --update-adc" in before
    assert "starts signed out" in before
    assert text.index("gcloud auth login --update-adc") < text.index("./tools/gcp-guided-setup/audit-gcp-estate.sh")
    # one sign-in form in both places a reader starts from
    assert "gcloud auth login --update-adc" in _guide()["before"][0]["commands"]


def test_a_run_that_may_pause_is_told_to_use_a_persistent_cloud_shell():
    note = " ".join(_guide()["before"][0]["note"].split())
    before = " ".join(_section(WALKTHROUGH.read_text(encoding="utf-8"), "Before you start").split())
    for text in (note, before):
        assert "Google Cloud console" in text and "git clone" in text, text[:80]


def test_the_key_is_downloaded_as_soon_as_script_step_5_makes_it():
    access = next(s for s in _guide()["plans"][0]["steps"] if "--step 5" in s.get("commands", ""))
    assert "as soon as script step 5 makes it" in " ".join(access["do"].split())
    step5 = _section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 5")
    assert "as soon as script step 5 makes it" in " ".join(step5.split())


# F17 ── the audit-settings backup leaves Cloud Shell with the key and the answers ────────────────


def test_the_step_10_card_downloads_the_audit_settings_backup():
    # Script step 10 asks a question first, so since the 2026-10-12 page review (G14) the downloads are the next card,
    # never pasted behind it.
    after = _closing(_guide())
    i = next(i for i, s in enumerate(after) if "--step 10" in s.get("commands", ""))
    card = after[i + 1]
    assert BACKUP_LINE in card["commands"].splitlines()
    assert "abstract-audit-config-backup" in card["verify"]
    # The walkthrough holds one command per block (the tutorial pane joins a block's lines with "; "), so it
    # downloads the backup on its own, after a sentence saying it exists only when script step 6 changed the settings.
    assert "```bash\ncloudshell download ~/abstract-audit-config-backup-*.json\n```" in WALKTHROUGH.read_text(encoding="utf-8")


def test_the_step_10_card_says_temporary_only_for_cloud_shell():
    card = next(s for s in _closing(_guide()) if "--step 10" in s.get("commands", ""))
    do = " ".join(card["do"].split())
    assert "exist only in this Cloud Shell session" not in do
    assert "If you ran the setup in Cloud Shell" in do


def test_the_abstract_card_gives_the_window_to_connect():
    card = next(s for s in _closing(_guide()) if (s.get("abstract") or {}).get("integration") == "GCP Pub/Sub Source")
    assert "within 7 days of script step 4" in " ".join(card["verify"].split())


# F25 ── configWriter is needed at the scope, not always on the organization ──────────────────────


def test_config_writer_is_asked_for_at_your_scope():
    step2 = " ".join(_section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 2").split())
    assert "roles/logging.configWriter) at your scope" in step2
    assert "roles/logging.configWriter) on the organization, for the log sink" not in step2
    card = " ".join(next(s for s in _guide()["before"] if "--step 2" in s.get("commands", ""))["do"].split())
    assert "at your scope" in card


# F27 ── the Data Access template works at a folder or a project too ─────────────────────────────


def test_no_gap_calls_the_data_access_template_organization_only():
    assert not [gap for gap in _guide()["gaps"] if "Data Access" in gap and "organization only" in gap]


def test_the_folder_and_project_data_access_cards_name_the_template():
    # Every guided-script plan (one with script step 4); the Terraform and Infrastructure Manager plans deploy the
    # template from its tutorial instead.
    scripted = [p for p in _guide()["plans"] if any("--step 4" in s.get("commands", "") for s in p["steps"])]
    assert {p["id"] for p in scripted} == {"organization", "folder", "projects-filtered", "project"}
    for plan in scripted:
        card = next(s for s in plan["steps"] if "--step 6" in s.get("commands", ""))
        assert card.get("template") == "gcp-foundation-data-access-audit-logs", plan["id"]


# F35 ── script step 6 is where identity is recorded ──────────────────────────────────────────────


def test_walkthrough_step_6_names_the_identity_services():
    step6 = " ".join(_section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 6").split())
    for name in ("iam.googleapis.com", "sts.googleapis.com", "iamcredentials.googleapis.com"):
        assert name in step6, name


def test_walkthrough_step_3_says_what_turns_on_monitoring():
    step3 = " ".join(_section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 3").split())
    assert "if you add script steps 7 and 8" not in step3
    # Round 2 m10: script step 8 checks and turns on the Monitoring API itself; re-running step 3 fixes nothing.
    assert "Script step 8 turns on the Monitoring API itself" in step3
    assert "run script step 3 again" not in WALKTHROUGH.read_text(encoding="utf-8")


# F1 ── identity is switched on as iam and sts, and routed as iamcredentials and sts ─────────────


def test_identity_page_matches_the_script_and_the_terraform_route():
    text = (DOCS / "IDENTITY.md").read_text(encoding="utf-8")
    flat = " ".join(text.split())
    assert "do not accept its defaults" not in flat
    hcl = re.search(r"```hcl\n(.*?)```", text, re.S).group(1)
    assert '"iam.googleapis.com"' in hcl and '"sts.googleapis.com"' in hcl
    assert "iamcredentials" not in hcl
    assert "acknowledge_authoritative_overwrite = true" in hcl
    assert "identity_access" in flat and "data_access_all" in flat
    assert "does nothing without `data_access_all`" in flat


def test_troubleshooting_routes_identity_through_identity_access():
    row = next(l for l in (DOCS / "TROUBLESHOOTING.md").read_text(encoding="utf-8").splitlines()
               if l.startswith("| Data Access events missing"))
    assert "identity_access" in row and "data_access_all" in row
    assert "iam.googleapis.com" in row and "sts.googleapis.com" in row
    assert "guided step" not in row


# F36 ── the orphaned preflight tutorial is gone, and nothing points at it ─────────────────────────


def test_the_orphaned_guided_setup_tutorial_is_gone():
    assert not (REPO / "tools" / "gcp-guided-setup" / "TUTORIAL.md").exists()


# Workspace key: outside the checkout, and checking it never switches the operator's gcloud account


def test_workspace_terraform_key_is_written_outside_the_checkout():
    text = (DOCS / "WORKSPACE.md").read_text(encoding="utf-8")
    assert "keys create ~/abstract-keys/abstract-workspace-key.json" in text
    assert "keys create ws-key.json" not in text
    assert "activate-service-account" not in text


# Copy-paste safety: zsh without interactivecomments passes `# words` to the command as arguments.


def _shell_comments(block: str) -> list[str]:
    lines = block.splitlines()
    def shebang(i):   # a script's first line: the block's own, or the first line of a heredoc
        return lines[i].startswith("#!") and (i == 0 or "<<" in lines[i - 1])
    return [l for i, l in enumerate(lines)
            if (l.strip().startswith("#") and not shebang(i)) or re.search(r"\s#\s", l)]


def test_no_copied_shell_block_carries_a_comment():
    found = [f"{where}: {line.strip()[:60]}" for where, block in _command_blocks() for line in _shell_comments(block)]
    assert found == []


def test_the_comment_check_bites():
    assert _shell_comments("ls   # list\n# note\necho a") == ["ls   # list", "# note"]
    assert _shell_comments("#!/bin/sh\necho '#x'") == []
    assert _shell_comments("cat > f <<'EOF'\n#!/bin/sh\nEOF") == []
    assert _shell_comments("echo a\n#!/bin/sh") == ["#!/bin/sh"]


def test_every_documented_key_is_created_outside_the_checkout():
    found = [f"{where}: {line.strip()[:70]}" for where, block in _command_blocks() for line in block.splitlines()
             if "keys create" in line and "~/abstract-keys/" not in line]
    assert found == []


# preflight.sh asks Google with testIamPermissions; it no longer scans role bindings (audit lane, 0d75e30).


def test_the_preflight_docs_describe_the_permission_question_not_a_binding_scan():
    scripts = " ".join((DOCS / "SCRIPTS.md").read_text(encoding="utf-8").split())
    assert "bound to you" not in scripts and "reads the IAM policy" not in scripts
    assert "testIamPermissions" in scripts and "could not check" in scripts
    assert "Without the org-scope checks are skipped" not in scripts
    assert "That is how the blocker path" not in scripts
    permissions = " ".join((DOCS / "PERMISSIONS.md").read_text(encoding="utf-8").split())
    assert "direct grants only" in permissions


def test_no_gcp_page_asks_for_the_usage_reports_scope():
    # Abstract's Google Workspace integration requests only admin.reports.audit.readonly (verified in the
    # integration's source 2026-10-11); delegating usage.readonly as well grants more than it uses.
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    pages = [*root.glob("docs/public/gcp/*.md"), root / "tools/guides/gcp.yml", root / "tools/gcp-guided-setup/WALKTHROUGH.md"]
    offenders = [p.name for p in pages if "admin.reports.usage.readonly" in p.read_text(encoding="utf-8")]
    assert not offenders, offenders


# Round 2 M3 ── data_access_services is read only with data_access_all: an example without it routes nothing ─

_ANY_FENCE = re.compile(r"```[\w-]*\n(.*?)```", re.S)


def _example_pages():
    pages = [GUIDE, WALKTHROUGH, *sorted(DOCS.glob("*.md"))]
    for t in sorted((REPO / "templates" / "gcp").glob("*/")):
        pages += [p for p in (t / "TUTORIAL.md", t / "README.md", t / "template.yml") if p.is_file()]
    return pages


def _sets_data_access_services(block: str) -> bool:
    """An uncommented `data_access_services = [...]` with at least one service in it. An empty list (every
    service) and a commented line are not an example of the list being used."""
    for line in block.splitlines():
        code = line.split("#", 1)[0]
        m = re.search(r"\bdata_access_services\s*=\s*\[(.*)", code)
        if m and not m.group(1).strip().startswith("]"):
            return True
    return False


def _orphaned_data_access_services_examples():
    found = []
    for page in _example_pages():
        text = page.read_text(encoding="utf-8")
        for m in _ANY_FENCE.finditer(text):
            if _sets_data_access_services(m.group(1)) and "data_access_all" not in m.group(1):
                found.append(f"{page.relative_to(REPO)}:{text[:m.start()].count(chr(10)) + 1}")
    return found


def test_no_example_sets_data_access_services_without_data_access_all():
    assert _orphaned_data_access_services_examples() == []


def test_the_orphan_check_bites():
    assert _sets_data_access_services('log_categories = ["admin_activity"]\ndata_access_services = ["bigquery.googleapis.com"]')
    assert not _sets_data_access_services('# data_access_services = ["bigquery.googleapis.com"]')
    assert not _sets_data_access_services("data_access_services = []")


def test_the_infra_manager_tfvars_example_matches_the_audit_root():
    text = (DOCS / "DEPLOY-INFRA-MANAGER.md").read_text(encoding="utf-8")
    sec = _section(text, "Step 7 — Write your values")
    first = re.search(r"```hcl\n(.*?)```", sec, re.S).group(1)
    assert 'log_categories = ["admin_activity", "system_event", "policy_denied", "identity_access"]' in first, first
    assert "firewall" not in first and "dns_queries" not in first
    assert "gcp-source-network-threat-logs" in sec and "--inputs-file" in sec
    # Re-pinned 2026-10-20: the path ran once, on one folder (VERIFIED.md), so the page says what was tested and in
    # which order, and still never calls a section "verified working".
    assert "verified working" not in sec.lower() and "Not yet run end to end" not in text
    head = " ".join(text[:text.index("## Prerequisites")].split())
    assert "Tested on 19 October 2026" in head and "11 resources to create, none to destroy" in head
    order = ["--for infra-manager-sa", "Preview", "Export the preview", "Apply"]
    assert [head.index(w) for w in order] == sorted(head.index(w) for w in order), head


def test_the_infra_manager_data_access_example_keeps_the_default_services():
    # Round 3 NM5: the example set data_access_services = [bigquery, storage], dropping cloudkms, while the
    # foundation it points to turns KMS Data Access on: those logs would be billed and never routed.
    sec = _section((DOCS / "DEPLOY-INFRA-MANAGER.md").read_text(encoding="utf-8"), "Step 7 — Write your values")
    blocks = re.findall(r"```hcl\n(.*?)```", sec, re.S)
    assert any("data_access_all" in b for b in blocks)
    assert not any("data_access_services" in b for b in blocks), blocks
    flat = " ".join(sec.split())
    assert "cloudkms.googleapis.com" in flat and "gcp-foundation-data-access-audit-logs" in flat


# Round 2 M4 ── an Infra Manager delete runs a destroy, which prevent_destroy refuses ─────────────────────


def test_the_infra_manager_teardown_abandons_then_deletes_in_order():
    sec = _section((DOCS / "DEPLOY-INFRA-MANAGER.md").read_text(encoding="utf-8"), "Teardown")
    flat = " ".join(sec.split())
    assert "destroys the resources it created" not in flat
    assert "prevent_destroy" in flat
    block = "".join(re.findall(r"```bash\n(.*?)```", sec, re.S))      # one command per block, in order
    assert "gcloud infra-manager deployments delete" in block and "--delete-policy=abandon" in block
    order = [block.index(c) for c in ("--delete-policy=abandon", "gcloud logging sinks delete",
                                      "gcloud pubsub subscriptions delete", "gcloud pubsub topics delete")]
    assert order == sorted(order), block
    assert "--organization=" in block[block.index("gcloud logging sinks delete"):].splitlines()[0]
    assert "gcloud iam service-accounts delete" in block


# Round 2 m1 ── the audit roots route Cloud Audit Logs only, and existing deployments are told to re-apply ──


def test_filters_page_does_not_teach_firewall_in_the_audit_root():
    text = (DOCS / "FILTERS.md").read_text(encoding="utf-8")
    first = re.search(r"```hcl\n(.*?)```", text, re.S).group(1)
    assert "firewall" not in first and "dns_queries" not in first, first


def test_every_audit_root_tells_existing_deployments_to_re_apply():
    import yaml
    for scope in ("organization", "folder", "project"):
        doc = yaml.safe_load((REPO / "templates" / "gcp" / f"gcp-source-audit-logs-{scope}" / "template.yml").read_text())
        note = " ".join(" ".join(doc["prerequisites"]).split())
        assert "managed-by marker" in note and "gcp-source-network-threat-logs" in note, scope
        readme = " ".join((REPO / "templates" / "gcp" / f"gcp-source-audit-logs-{scope}" / "README.md").read_text().split())
        assert "managed-by marker" in readme, scope


# Round 2 m4 ── step 7 prints one Workspace scope, so no page asks for two ─────────────────────────────────

SCOPE_COUNT = re.compile(r"\btwo (?:read-only |Reports |OAuth )*scopes\b|\bboth (?:read-only |Reports |OAuth )*scopes\b"
                         r"|\b2 scopes\b|\bscopes (?:are|is) (?:the )?(?:two|both|2)\b|admin\.reports\.\*", re.I)


def test_no_gcp_page_counts_two_workspace_scopes():
    pages = [GUIDE, WALKTHROUGH, *sorted(DOCS.glob("*.md")),
             *sorted((REPO / "templates" / "gcp" / "gcp-source-google-workspace-logs").glob("*.md")),
             REPO / "templates" / "gcp" / "gcp-source-google-workspace-logs" / "template.yml", REPO / "SECURITY.md"]
    found = [f"{p.relative_to(REPO)}: {m.group(0)}" for p in pages for m in SCOPE_COUNT.finditer(p.read_text(encoding="utf-8"))]
    assert found == []
    step7 = " ".join(_section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 7").split())
    assert "admin.reports.audit.readonly" in step7


def test_the_scope_count_check_bites():
    for bad in ("the two read-only scopes the script prints", "Re-paste both scopes", "client ID + 2 scopes",
                "for the two read-only Reports scopes only",
                "Workspace scopes are the two `admin.reports.*.readonly` and nothing else",   # round 3: PERMISSIONS.md
                "the scopes are both read-only"):
        assert SCOPE_COUNT.search(bad), bad
    assert not SCOPE_COUNT.search("the one read-only scope the script prints")


# Round 2 m5 ── say what the linked Google pages say: shared Workspace logs can reach Cloud Logging, and
# BigQuery writes its Data Access logs by default ─────────────────────────────────────────────────────────

ABSOLUTE_WORKSPACE = ("never touches Cloud Logging", "never pass through Cloud Logging",
                      "no sink filter at any scope will ever produce it", "no sink, topic or filter at any scope will collect it",
                      "do NOT go through Cloud")
SHARE_URL = "https://docs.cloud.google.com/logging/docs/audit/configure-gsuite-audit-logs#share_audit_logs"
SETUP = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
WS = REPO / "templates" / "gcp" / "gcp-source-google-workspace-logs"


def test_no_page_says_workspace_logs_can_never_reach_cloud_logging():
    pages = [GUIDE, WALKTHROUGH, SETUP, *sorted(DOCS.glob("*.md")), WS / "TUTORIAL.md", WS / "template.yml"]
    found = [f"{p.name}: {b}" for p in pages for b in ABSOLUTE_WORKSPACE
             if b in " ".join(p.read_text(encoding="utf-8").replace('"\n  why "', " ").split())]
    assert found == []
    for page in (DOCS / "WORKSPACE.md", WS / "TUTORIAL.md"):
        flat = " ".join(page.read_text(encoding="utf-8").split())
        assert SHARE_URL in flat and "identity_access" in flat and "Reports API" in flat, page.name


def test_the_two_switches_say_bigquery_needs_only_routing():
    do = " ".join(next(s for s in _guide()["plans"][0]["steps"] if "--step 6" in s.get("commands", ""))["do"].split())
    script = SETUP.read_text(encoding="utf-8")
    step6 = script[script.index("step6() {"):script.index("step7() {")]
    for where, text in (("gcp.yml", do), ("script step 6", step6)):
        assert "Either alone does nothing" not in text, where
        assert "BigQuery" in text and "only the routing switch" in " ".join(text.replace('"\n  why "', " ").split()), where


# Round 3 m5 ── the BigQuery exception wherever Data Access is said to be off, or to need both switches ─────
# Google's audit overview: Data Access audit logs, except BigQuery's, are off by default. Round 2 fixed gcp.yml and
# the script only; the walkthrough, SETUP, FILTERS, DATAFLOW, the templates and the Terraform comments kept the
# absolute claim. Every such statement must name BigQuery within the same passage.
ABSOLUTE_OFF = re.compile(r"\bOnly Data Access is off by default|either (?:switch )?alone does nothing"
                          r"|Data Access (?:audit )?logs are off (?:by default|until)|matches \W*nothing\W* until"
                          r"|until (?:then|it is on|they are on),? (?:such |a sink )?(?:a )?filter[^.]{0,40}matches \W*nothing"
                          r"|names them matches nothing"
                          r"|both required|one alone does nothing|data[_ ]access\s+off by default"
                          r"|routes \W*nothing\W* on its own", re.I)


def _off_pages():
    gcp = REPO / "templates" / "gcp"
    pages = [GUIDE, WALKTHROUGH, *sorted(DOCS.glob("*.md")), *sorted((REPO / "tools" / "gcp-guided-setup").glob("*.sh"))]
    for t in [*sorted(gcp.glob("gcp-*/")), *sorted((gcp / "_modules").glob("*/"))]:
        pages += [p for p in (t / "TUTORIAL.md", t / "README.md", t / "template.yml", t / "diagram.spec.json") if p.is_file()]
        pages += sorted(t.glob("*.tf"))
    return pages


def test_every_data_access_off_claim_names_the_bigquery_exception():
    found, seen = [], 0
    for p in _off_pages():
        text = " ".join(p.read_text(encoding="utf-8").replace("\\n", " ").replace("#", " ").replace('"\n  why "', " ").split())
        for m in ABSOLUTE_OFF.finditer(text):
            seen += 1
            if "BigQuery" not in text[max(0, m.start() - 250):m.end() + 250]:
                found.append(f"{p.relative_to(REPO)}: ...{text[max(0, m.start() - 60):m.end() + 40]}...")
    assert seen >= 10, seen                                  # an empty scan proves nothing
    assert found == [], "\n".join(found)


def test_the_absolute_off_check_bites():
    for bad in ("Data Access logs are off until two switches are both on.", "Either switch alone does nothing, silently.",
                "Only Data Access is off by default.", "a filter referencing data_access matches nothing until they are enabled",
                "## 6. Two switches, both required", "data_access   OFF BY DEFAULT and dominated by DATA_READ"):
        assert ABSOLUTE_OFF.search(bad), bad


# Round 2 m8 ── script step 9 proves the sink and the topic; Abstract's side is proven in Abstract ────────

OVERCLAIM = re.compile(r"test event\W+end to end|flows\W+end to end|delivers\W+end to end|pipeline\W+end to end", re.I)


def test_the_end_to_end_check_bites_through_punctuation():
    # Round 3 m8: "A fresh test event, end to end, on a probe subscription" got past the literal phrase.
    assert OVERCLAIM.search("| 9 | A fresh test event, end to end, on a probe subscription of its own |")
    assert not OVERCLAIM.search("A fresh test event from the sink to the topic, on a probe subscription of its own")


def test_no_gcp_page_says_the_probe_tests_end_to_end():
    pages = [GUIDE, WALKTHROUGH, *sorted(DOCS.glob("*.md")), REPO / "tools" / "templates" / "generate.py"]
    for t in sorted((REPO / "templates" / "gcp").glob("gcp-*/")):
        pages += [p for p in (t / "TUTORIAL.md", t / "README.md", t / "template.yml", t / "main.tf") if p.is_file()]
    found = [f"{p.relative_to(REPO)}: {m.group(0)}" for p in pages
             for m in OVERCLAIM.finditer(" ".join(p.read_text(encoding="utf-8").split()))]
    assert found == []


# Round 2 n14 ── a probe subscription sees the whole stream: one small pull can miss the probe on a busy org ─

_PULL = re.compile(r"subscriptions pull\b[^\n]*")


def _probe_pages():
    pages = [GUIDE, WALKTHROUGH, *sorted(DOCS.glob("*.md"))]
    for t in sorted((REPO / "templates" / "gcp").glob("gcp-*/")):
        pages += [p for p in (t / "TUTORIAL.md", t / "README.md", t / "template.yml") if p.is_file()]
    return pages


def test_every_documented_probe_pull_drains_like_the_script():
    bad = []
    for p in _probe_pages():
        for m in _PULL.finditer(p.read_text(encoding="utf-8")):
            line = m.group(0)
            if '"$SUB"' in line or "abstract-audit-logs-sub" in line:
                continue                                   # a never-run warning, not a probe
            limit = re.search(r"--limit=(\d+)", line)
            if not limit or int(limit.group(1)) < 1000 or "--auto-ack" not in line:
                bad.append(f"{p.relative_to(REPO)}: {line.strip()[:90]}")
    assert bad == []
    # The organization tutorial runs script step 9 instead of a pasted loop: the tutorial pane joins a block's
    # lines with "; " (measured 2026-10-12), so a multi-line loop cannot be copied from it.
    text = (REPO / "templates" / "gcp" / "gcp-source-audit-logs-organization" / "TUTORIAL.md").read_text(encoding="utf-8")
    sec = text[text.index("### The test that actually proves it"):].split("\n## ", 1)[0]
    assert "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 9" in sec and "for i in" not in sec


# Round 3 n14 ── the drain itself: each round keeps pulling until a pull returns nothing, as the script does ───
# The check above held only the flags. Each documented loop did ONE pull a round, so when Pub/Sub returns short
# batches while a backlog remains (test_gcp_setup_probe.py), the probe's own event is never reached on a busy
# organization. Every needle loop is now RUN, extracted from its page, against a stub that returns at most 50
# messages a pull with the probe event at position 1,501: twenty single pulls read 1,000 and miss it.
_STUB_PULL = r"""#!/usr/bin/env bash
case "$*" in
  *"subscriptions pull"*)
    n=$(cat "$STUB/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$STUB/n"
    python3 - "$n" <<'PY'
import base64, json, sys
first = int(sys.argv[1]) * 50
out = []
for i in range(first, min(first + 50, 2000)):
    body = "entry %d" % i
    if i == 1500:
        body = "abstract-probe-topic GenerateAccessToken sa@p.iam.gserviceaccount.com abstract-probe-topic-1"
    out.append({"ackId": str(i), "message": {"data": base64.b64encode(body.encode()).decode()}})
print(json.dumps(out))
PY
    ;;
esac
exit 0
"""


def _loop_blocks(text):
    """Every `for i in $(seq ...)` loop that pulls a probe subscription, whole: from its line to the done that
    closes it (do/done counted, since generated READMEs drop the indentation), dedented by the for line's."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not re.match(r"\s*for i in \$\(seq ", line):
            continue
        depth, j = 0, i
        while j < len(lines):
            w = lines[j].strip()
            if re.match(r"(for|while)\b.*\bdo$", w):
                depth += 1
            elif w == "done":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        block = lines[i:j + 1]
        if i and lines[i - 1].lstrip().startswith("END="):
            block = [lines[i - 1]] + block              # the deadline the drain stops at
        if any("subscriptions pull" in b for b in block):
            pad = len(line) - len(line.lstrip())
            yield "\n".join(b[pad:] if b[:pad].strip() == "" else b for b in block)


def test_every_documented_needle_probe_drains_and_finds_an_event_behind_a_backlog(tmp_path):
    import os
    import subprocess
    b = tmp_path / "bin"
    b.mkdir()
    (b / "gcloud").write_text(_STUB_PULL)
    (b / "gcloud").chmod(0o755)
    ran, any_message = [], []
    for p in _probe_pages():
        for k, block in enumerate(_loop_blocks(p.read_text(encoding="utf-8"))):
            where = f"{p.relative_to(REPO)}#{k}"
            if "grep -c ." in block:
                # Any message at all is the event these probes wait for (billing, network threats): the first
                # non-empty pull ends them, so there is nothing to drain past.
                assert '-gt 0 ] && { echo "FOUND' in block, where
                any_message.append(where)
                continue
            stub = tmp_path / where.replace("/", "_")
            stub.mkdir()
            script = "sleep() { :; }\n" + block.replace("<log-project-id>", "p")
            env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "STUB": str(stub), "PROBE": "probe",
                   "LOG_PROJECT": "p", "TEST_SA": "sa@p.iam.gserviceaccount.com", "TOPIC": "abstract-probe-topic-1"}
            r = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=120)
            assert "FOUND" in r.stdout, f"{where}: the loop never reached the probe event behind 1,500 messages\n{block}"
            ran.append(where)
    # Every needle probe the docs carry, counted, so an empty scan cannot pass. Since the 2026-10-12 re-check (G13
    # residue) the tutorials, the template READMEs, ABSTRACT-INTEGRATION.md and SCRIPTS.md run script step 9 instead.
    # Two remain, in the identity and troubleshooting references, and each must still drain past a backlog.
    assert sorted(ran) == ["docs/public/gcp/IDENTITY.md#0", "docs/public/gcp/TROUBLESHOOTING.md#0"], ran
    assert any_message == [], any_message


# Round 2 m9 ── name both key-creation constraints, and link the page for each step's own action ──────────

LEGACY, MANAGED = "iam.disableServiceAccountKeyCreation", "iam.managed.disableServiceAccountKeyCreation"


def _plain(text):
    return " ".join(text.replace(MANAGED, "<MANAGED>").split())


def test_every_page_that_names_the_key_constraint_names_both():
    import yaml
    org = yaml.safe_load((REPO / "templates" / "gcp" / "gcp-source-audit-logs-organization" / "template.yml").read_text())
    step3 = _section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 3")
    texts = {"gcp.yml": GUIDE.read_text(encoding="utf-8"), "WALKTHROUGH step 3": step3,
             "PERMISSIONS.md": (DOCS / "PERMISSIONS.md").read_text(encoding="utf-8"),
             "org prerequisites": " ".join(org["prerequisites"])}
    for where, text in texts.items():
        plain = _plain(text)
        assert LEGACY in plain, where
        assert "<MANAGED>" in plain, where


def _step(pred):
    return next(s for s in [*_guide()["before"], *_guide()["plans"][0]["steps"]] if pred(s))


def test_each_step_links_the_page_for_its_own_action():
    import yaml
    s12 = _step(lambda s: "--step 2" in s.get("commands", ""))
    assert {"test-iam-permissions-org", "test-iam-permissions-folder", "test-iam-permissions"} <= set(s12["docs"])
    s3 = _step(lambda s: s.get("commands", "").strip().endswith("--step 3"))
    assert "org-policy-constraints-list" in s3["docs"]
    refs = lambda t: yaml.safe_load((REPO / "templates" / "gcp" / t / "template.yml").read_text())["references"]
    assert "gcs-pubsub-notifications" in refs("gcp-source-cloud-storage-bucket-logs")
    assert "gcs-bucket-lock" in refs("gcp-archive-log-bucket")
    assert {"lb-logging-global", "cloud-ids-logging"} <= set(refs("gcp-source-network-threat-logs"))
    steps = [s for p in _guide()["plans"] for s in p["steps"]] + _guide().get("after", [])
    by_template = {}
    for s in steps:
        if s.get("template"):
            by_template.setdefault(s["template"], set()).update(s.get("docs", []))
    assert "gcs-pubsub-notifications" in by_template["gcp-source-cloud-storage-bucket-logs"]
    assert "gcs-bucket-lock" in by_template["gcp-archive-log-bucket"]
    # The network template is a step again (the extended GCP Pub/Sub parser keeps its logs, 2026-10-19): its card links
    # the pages for turning each log on, and the asset and Security Command Center cards their own.
    assert {"firewall-rules-logging", "cloud-dns-logging", "vpc-flow-logs"} <= by_template["gcp-source-network-threat-logs"]
    assert "asset-feeds" in by_template["gcp-source-asset-and-iam-changes"]
    assert "scc-notifications" in by_template["gcp-source-security-command-center-findings"]


# Round 2 m11 ── wherever Google's backlog page is linked, say why the alert keeps the global metric ───────

BACKLOG_URL = "https://docs.cloud.google.com/pubsub/docs/monitoring"


def _has_rationale(text):
    flat = " ".join(text.split())
    return "oldest_unacked_message_age" in flat and "8 points in 24 hours" in flat and "TROUBLESHOOTING.md" in flat


def test_every_backlog_link_carries_the_reason_for_the_global_metric():
    card = next(s for s in _closing(_guide()) if "--step 8" in s.get("commands", ""))
    assert "pubsub-monitoring" in card["docs"] and _has_rationale(card["do"])
    mon = REPO / "templates" / "gcp" / "gcp-monitoring-pipeline-health-alerts"
    texts = {"WALKTHROUGH step 8": _section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 8"),
             "monitoring README": (mon / "README.md").read_text(encoding="utf-8"),
             "monitoring TUTORIAL": (mon / "TUTORIAL.md").read_text(encoding="utf-8")}
    guide = (DOCS / "GUIDE.md").read_text(encoding="utf-8")
    texts.update({f"GUIDE.md card {i}": c for i, c in enumerate(guide.split("\n\n")) if BACKLOG_URL in c})
    for where, text in texts.items():
        if BACKLOG_URL in text:
            assert _has_rationale(text), where


# Round 2 n8 ── the two switches name token minting differently, so the lists are not identical ────────────


def test_setup_names_the_token_minting_exception_to_matching_lists():
    flat = " ".join((DOCS / "SETUP.md").read_text(encoding="utf-8").split())
    assert "Keep the service lists **identical**" not in flat
    assert "iam.googleapis.com" in flat and "iamcredentials.googleapis.com" in flat and "identity_access" in flat
    assert "gcp-foundation-data-access-audit-logs/TUTORIAL.md#record-identity-token-minting-and-federation" in flat


# Round 2 n10, n11 ── the walkthrough matches what the script asks for, in the order a reader pastes ───────


def test_walkthrough_names_the_data_access_admin_for_each_scope():
    step2 = " ".join(_section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 2").split())
    line = next(l for l in step2.split(" - ") if "Data Access logs" in l)
    for role in ("Organization Admin", "Folder Admin", "Project IAM Admin", "Security Admin"):
        assert role in line, (role, line)
    assert "Organization Admin or Security Admin on the same scope" not in step2


def test_walkthrough_downloads_the_key_after_the_step_that_makes_it():
    step5 = _section(WALKTHROUGH.read_text(encoding="utf-8"), "Script step 5")
    assert step5.index("abstract-gcp-setup.sh --step 5") < step5.index("cloudshell download ~/abstract-keys/abstract-pubsub-key.json")


# Round 2 n16, n17 ── one sanctioned billing-account sentence; the old, stronger claims are gone ───────────

SANCTIONED_BILLING = ("An organization sink routes the organization and the folders and projects under it; a billing account "
                      "is a separate resource, so its logs are collected with a sink created on the billing account itself.")
OLD_BILLING = re.compile(r"outside the organi[sz]ation|no organi[sz]ation sink|outside the (?:GCP )?(?:resource )?hierarchy|"
                         r"out-of-hierarchy|organi[sz]ation sinks? never sees? them|invisible to org|completely miss", re.I)


def _billing_pages():
    # Round 3 n16: the module and the Terraform comments and descriptions (terraform-docs renders variables.tf into
    # the module README) and the diagram labels carry the claim too, so every one of them is read.
    pages = [GUIDE, WALKTHROUGH, *sorted(DOCS.glob("*.md")), *sorted((REPO / "tools" / "gcp-guided-setup").glob("*.sh"))]
    gcp = REPO / "templates" / "gcp"
    for t in [*sorted(gcp.glob("gcp-*/")), *sorted((gcp / "_modules").glob("*/"))]:
        pages += [p for p in (t / "TUTORIAL.md", t / "README.md", t / "template.yml", t / "diagram.spec.json")
                  if p.is_file()]
        pages += sorted(t.glob("*.tf"))
    return pages


def _billing_text(p):
    # Newlines inside a JSON label or a HCL heredoc are written as \n; a comment's "#" splits a sentence in two.
    return " ".join(p.read_text(encoding="utf-8").replace("\\n", " ").replace("#", " ").split())


def test_no_page_carries_the_old_billing_claims():
    pages = _billing_pages()
    assert len(pages) > 60 and any("_modules" in str(p) for p in pages)
    found = [f"{p.relative_to(REPO)}: {m.group(0)}" for p in pages for m in OLD_BILLING.finditer(_billing_text(p))]
    assert found == []


def test_the_billing_rows_use_the_sanctioned_sentence():
    for page in (DOCS / "TROUBLESHOOTING.md", DOCS / "SETUP.md", REPO / "tools" / "gcp-guided-setup" / "audit-gcp-estate.sh"):
        assert SANCTIONED_BILLING in " ".join(page.read_text(encoding="utf-8").split()), page.name


def test_the_old_billing_check_bites():
    for bad in ("Billing accounts sit outside the hierarchy.", "An organization sink never sees them",
                "invisible to Org sinks", "out-of-hierarchy billing", "sit outside the organization",
                "Billing Account audit logs sit outside the resource hierarchy entirely",            # round 3
                "Billing accounts sit outside the GCP resource hierarchy",
                "you will completely miss billing IAM changes"):
        assert OLD_BILLING.search(bad), bad


# Round 2 n18 ── Google's name for the log is Policy Denied ───────────────────────────────────────────────


def test_the_policy_log_is_called_by_googles_name():
    for page in (GUIDE, DOCS / "GUIDE.md"):
        flat = " ".join(page.read_text(encoding="utf-8").split())
        assert "System Event and Policy audit logs" not in flat, page.name
        assert "System Event and Policy Denied audit logs" in flat, page.name


# Round 3 NM9 ── what Google's iamcredentials audit page lists, stated as it is, everywhere the claim appears.
# Read 2026-10-12 (https://docs.cloud.google.com/iam/docs/audit-logging/audit-logging-iamcreds). The page
# disagrees with itself: its "Methods by permission type" table lists GenerateAccessToken and SignJwt under
# ADMIN_READ and GenerateIdToken, SignBlob and SignJwt under DATA_READ; its per-method entries give SignBlob,
# SignJwt and GenerateIdToken one DATA_READ permission (iam.serviceAccounts.getAccessToken) and one ADMIN_READ
# permission each, and GenerateAccessToken only ADMIN_READ. Round 2 copied the per-method view alone as
# "under both", which the table contradicts; the table alone would overclaim the other way.
IAMCREDS_TABLE = ("Google's table of methods by permission type lists GenerateAccessToken and SignJwt under ADMIN_READ, "
                  "and GenerateIdToken, SignBlob and SignJwt under DATA_READ")
IAMCREDS_ENTRIES = "its per-method entries give SignBlob, SignJwt and GenerateIdToken one ADMIN_READ and one DATA_READ permission each"
IAMCREDS_ADVICE = "add DATA_READ on iam.googleapis.com to be sure of SignBlob and GenerateIdToken"
UNDER_BOTH = re.compile(r"SignBlob[^.]*\bunder both\b|\bunder both\b[^.]*SignBlob")
IAMCREDS_PAGES = [DOCS / "IDENTITY.md",
                  REPO / "templates" / "gcp" / "gcp-foundation-data-access-audit-logs" / "TUTORIAL.md",
                  SETUP.parent / "audit-gcp-estate.sh"]


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").replace("`", "").replace('\\\n', " ").split())


def test_the_iamcredentials_permission_types_are_stated_as_google_lists_them():
    for p in IAMCREDS_PAGES:
        text = _flat(p)
        assert not UNDER_BOTH.search(text), f"{p.name}: says SignBlob is listed under both log types"
        for need in (IAMCREDS_TABLE, IAMCREDS_ENTRIES, IAMCREDS_ADVICE):
            assert need in text, f"{p.name}: {need}"


def test_the_under_both_check_bites():
    assert UNDER_BOTH.search("Google lists SignBlob, SignJwt and GenerateIdToken under both ADMIN_READ and DATA_READ")
    assert not UNDER_BOTH.search(IAMCREDS_TABLE + ". " + IAMCREDS_ENTRIES)
