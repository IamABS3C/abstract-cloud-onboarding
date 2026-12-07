"""Every option the code accepts is in the help or the item lists, and the other way round (options_catalog.py).

Each control below changes one input and proves the check fails, so a pass is not a check that cannot fail."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import options_catalog as oc  # noqa: E402


@pytest.fixture(scope="module")
def g():
    return oc.gather()


def _with(g, **cli):
    h = dict(g)
    h["_cli"] = {**g["_cli"], **cli}
    return h


def test_every_option_is_listed_and_the_list_is_current(g):
    assert oc.check(g) == []
    js, md = oc.render()
    assert oc.OUT_JSON.read_text(encoding="utf-8") == js, "options.json is stale: run options_catalog.py"
    assert oc.OUT_MD.read_text(encoding="utf-8") == md, "options-list.md is stale: run options_catalog.py"


def test_a_flag_the_help_leaves_out_fails(g):
    bad = oc.check(_with(g, value_flags=g["_cli"]["value_flags"] + ["zz-new-flag"]))
    assert any("--zz-new-flag is accepted" in b for b in bad)


def test_a_flag_only_the_help_names_fails(g):
    bad = oc.check(_with(g, help_flags=g["_cli"]["help_flags"] | {"zz-gone"}))
    assert any("names --zz-gone" in b for b in bad)


def test_a_waiver_that_is_no_longer_a_gap_fails(g, monkeypatch):
    # WAIVED is empty since the main merge (Round 6 documented every flag); a waiver for a documented flag must fail.
    monkeypatch.setattr(oc, "WAIVED", {("flag", "legacy-menu"): "test"})
    bad = oc.check(g)
    assert any("('flag', 'legacy-menu') is no longer a gap" in b for b in bad)


def test_an_action_the_help_leaves_out_fails(g):
    acts = copy.deepcopy(g["_cli"]["code_actions"]); acts["content"].add("zz-act")
    assert any("'content zz-act' works" in b for b in oc.check(_with(g, code_actions=acts)))


def test_a_list_action_the_help_leaves_out_fails(g):
    assert any("'list zz' works" in b for b in oc.check(_with(g, code_list=g["_cli"]["code_list"] | {"zz"})))


def test_an_installed_item_the_cli_cannot_name_fails(g):
    h = dict(g); h["_items"] = copy.deepcopy(g["_items"])
    h["_items"]["playbooks"].append({"name": "Abstract-Zz"}); h["playbooks"] = g["playbooks"] + ["Abstract-Zz"]
    assert any("playbook items" in b for b in oc.check(h))
    h = dict(g); h["dataConnectors"] = g["dataConnectors"][:1]
    assert any("connector items" in b for b in oc.check(h))


def test_a_vendor_the_cli_has_and_the_form_does_not_fails(g):
    h = dict(g); h["vendors"] = g["vendors"][:-1]
    assert any("vendor-* items" in b for b in oc.check(h))


def test_a_blank_line_inside_a_help_block_does_not_end_it():
    help_ = "Intro\n\nOptions\n  --one X   first\n\n  Kept from earlier:\n  --two Y   after a blank line\n\nExamples\n  x --three\n"
    block = oc._block(help_, "Options")
    assert "--one" in block and "--two" in block and "--three" not in block


def test_a_flag_in_any_help_block_but_the_examples_counts_as_documented():
    help_ = "Options\n  --one X\n\nOptions kept from the earlier scripts\n  --two Y\n\nExamples\n  x --three\n"
    text = oc._without_block(help_, "Examples")
    assert "--one" in text and "--two" in text and "--three" not in text
