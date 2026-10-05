"""The IAM wildcard rules in guard/abstract.guard, run with the real cfn-guard binary.

Exit codes are asserted exactly, never `!= 0`: cfn-guard 3.2.1 exits 19 for a non-compliant
template, 5 for a rules file it cannot parse and 101 when it panics (it does, on a filter applied
after an index, e.g. `x['Fn::If'][1][ PolicyDocument exists ]`). A `!= 0` assertion would read a
broken rules file or a crash as "the wildcard was caught".

A FAIL is only the right FAIL when the rule's own message is in the output and no
RequiredPropertyError is: before the rule unwrapped `Fn::If`, every `!If`-wrapped inline policy
failed on a missing PolicyDocument whatever it granted, so a wildcard fixture "failed" for the
wrong reason and the same policy with a scoped action failed too.
"""
from __future__ import annotations

import itertools
import json
import subprocess
from pathlib import Path

import pytest

from tools.templates import lint
from tools.templates.tests.conftest import need

FIXTURES = Path(__file__).parent / "fixtures" / "guard"

PASS, FAIL = 0, 19
ROLE_RULE = "no_admin_wildcards_role_inline"
USER_GROUP_RULE = "no_admin_wildcards_user_group_inline"
POLICY_RULE = "no_admin_wildcards"
WILDCARD = 'must not grant Action "*"'
SHAPE = "has a shape this rule cannot evaluate"
NOVALUE = {"Ref": "AWS::NoValue"}


def guard(path: Path) -> subprocess.CompletedProcess:
    need("cfn-guard")
    return subprocess.run(
        ["cfn-guard", "validate", "--rules", str(lint.GUARD_RULES), "--data", str(path),
         "--show-summary", "fail"],
        capture_output=True, text=True)


def assert_pass(r: subprocess.CompletedProcess) -> None:
    assert r.returncode == PASS, r.stdout + r.stderr


def assert_fail(r: subprocess.CompletedProcess, rule: str, message: str = WILDCARD) -> None:
    out = r.stdout + r.stderr
    assert r.returncode == FAIL, out
    assert f"abstract.guard/{rule}" in out, out
    assert message in out, out
    if message == WILDCARD:
        # A shape refusal is an `exists` disjunction failing, which cfn-guard reports AS a
        # RequiredPropertyError carrying the rule's message; a wildcard FAIL never is.
        assert "RequiredPropertyError" not in out, out


# --- the brief's positive controls, as short-form YAML (the form every real template uses) ---

def test_guard_unwraps_fn_if():
    """An inline policy behind `!If [Cond, {…Action: "*"…}, !Ref AWS::NoValue]` fails on the
    wildcard itself; the same policy with a scoped action passes."""
    assert_fail(guard(FIXTURES / "iam-role-inline-if-wildcard.yaml"), ROLE_RULE)
    assert_pass(guard(FIXTURES / "iam-role-inline-if-scoped.yaml"))


def test_guard_checks_the_false_branch_of_fn_if():
    assert_fail(guard(FIXTURES / "iam-role-inline-if-else-wildcard.yaml"), ROLE_RULE)


@pytest.mark.parametrize("fixture", ["iam-role-inline-novalue-item.yaml",
                                     "iam-role-inline-novalue-whole.yaml"])
def test_guard_skips_aws_novalue(fixture):
    assert_pass(guard(FIXTURES / fixture))


def test_guard_fails_a_plain_inline_policy_listing_a_wildcard():
    assert_fail(guard(FIXTURES / "iam-role-inline-list-wildcard.yaml"), ROLE_RULE)


def test_guard_unwraps_a_statement_level_fn_if():
    """Passed silently before: `when this.Action exists` skipped a statement that was an `!If`."""
    assert_fail(guard(FIXTURES / "iam-role-inline-statement-if-wildcard.yaml"), ROLE_RULE)


def test_guard_checks_user_inline_policies():
    """The real templates' IAM Users carry an `!If`-wrapped statement; no rule read User
    policies before."""
    assert_fail(guard(FIXTURES / "iam-user-inline-statement-if-wildcard.yaml"), USER_GROUP_RULE)


# --- every position the rule unwraps, for every resource type it covers ---
# Generated in long form ({"Fn::If": […]}), which is what the short-form tags above become, so a
# copy of the check that drifted in one position fails here by name.

def _stmt(action) -> dict:
    return {"Effect": "Allow", "Action": action, "Resource": "*"}


def _wrap(value, where: str):
    if where == "direct":
        return value
    if where == "then":
        return {"Fn::If": ["HasExtra", value, NOVALUE]}
    return {"Fn::If": ["HasExtra", NOVALUE, value]}


def _template(resources: dict) -> dict:
    return {"AWSTemplateFormatVersion": "2010-09-09",
            "Conditions": {"HasExtra": {"Fn::Equals": ["a", "a"]}},
            "Resources": resources}


def _inline(rtype: str, policy_at: str, statement_at: str, action) -> dict:
    statements = [_stmt("s3:GetObject"), _wrap(_stmt(action), statement_at)]
    policy = {"PolicyName": "p", "PolicyDocument": {"Version": "2012-10-17", "Statement": statements}}
    props = {"Policies": [{"PolicyName": "base", "PolicyDocument": {"Statement": [_stmt("s3:ListBucket")]}},
                          _wrap(policy, policy_at)]}
    if rtype == "AWS::IAM::Role":
        props["AssumeRolePolicyDocument"] = {"Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                            "Principal": {"Service": "lambda.amazonaws.com"}}]}
    return _template({"R": {"Type": rtype, "Properties": props}})


def _standalone(rtype: str, statement_at: str, action) -> dict:
    statements = [_stmt("s3:GetObject"), _wrap(_stmt(action), statement_at)]
    props = {"PolicyDocument": {"Version": "2012-10-17", "Statement": statements}, "Roles": ["r"]}
    if rtype == "AWS::IAM::Policy":
        props["PolicyName"] = "p"
    return _template({"P": {"Type": rtype, "Properties": props}})


def _write(tmp_path: Path, doc: dict) -> Path:
    path = tmp_path / "template.yaml"
    path.write_text(json.dumps(doc, indent=2))
    return path


INLINE_TYPES = {"AWS::IAM::Role": ROLE_RULE, "AWS::IAM::User": USER_GROUP_RULE,
                "AWS::IAM::Group": USER_GROUP_RULE}
# One Fn::If level is unwrapped per path: a statement-level !If inside a policy-level !If is a
# shape the rule refuses (test_unsupported_shapes_fail_closed), so it is not a position here.
POSITIONS = [("direct", "direct"), ("direct", "then"), ("direct", "else"),
             ("then", "direct"), ("else", "direct")]
WILDCARDS = {"scalar": "*", "list": ["s3:GetObject", "*"]}
SCOPED = {"scalar": "s3:PutObject", "list": ["s3:GetObject", "s3:PutObject"]}


def _cases(*axes):
    """Readable ids: AWS::IAM::Role-then-direct-scalar is a wildcard in a policy-level !If's
    true branch, in a plain statement, written as a scalar Action."""
    return [pytest.param(*c, id="-".join("-".join(x) if isinstance(x, tuple) else x for x in c))
            for c in itertools.product(*axes)]


@pytest.mark.parametrize("rtype,position,shape", _cases(INLINE_TYPES, POSITIONS, WILDCARDS))
def test_inline_wildcard_fails_in_every_position(tmp_path, rtype, position, shape):
    policy_at, statement_at = position
    assert_fail(guard(_write(tmp_path, _inline(rtype, policy_at, statement_at, WILDCARDS[shape]))),
                INLINE_TYPES[rtype])


@pytest.mark.parametrize("rtype,position,shape", _cases(INLINE_TYPES, POSITIONS, SCOPED))
def test_inline_scoped_action_passes_in_every_position(tmp_path, rtype, position, shape):
    policy_at, statement_at = position
    assert_pass(guard(_write(tmp_path, _inline(rtype, policy_at, statement_at, SCOPED[shape]))))


STANDALONE = ["AWS::IAM::Policy", "AWS::IAM::ManagedPolicy"]
STATEMENT_POSITIONS = ["direct", "then", "else"]


@pytest.mark.parametrize("rtype,statement_at,shape", _cases(STANDALONE, STATEMENT_POSITIONS, WILDCARDS))
def test_standalone_policy_wildcard_fails_in_every_position(tmp_path, rtype, statement_at, shape):
    assert_fail(guard(_write(tmp_path, _standalone(rtype, statement_at, WILDCARDS[shape]))), POLICY_RULE)


@pytest.mark.parametrize("rtype,statement_at,shape", _cases(STANDALONE, STATEMENT_POSITIONS, SCOPED))
def test_standalone_policy_scoped_action_passes_in_every_position(tmp_path, rtype, statement_at, shape):
    assert_pass(guard(_write(tmp_path, _standalone(rtype, statement_at, SCOPED[shape]))))


# --- shapes the rule cannot see through fail closed, with their own message ---
# cfn-guard has no recursion, so each unwrapped level is spelled out; anything deeper would
# otherwise be skipped by a `when … exists` and pass whatever it grants.

WILD_POLICY = {"PolicyName": "w", "PolicyDocument": {"Statement": [_stmt("*")]}}
SELECT = lambda value: {"Fn::Select": [0, [value]]}  # any intrinsic the rule does not unwrap


def _policy(statements) -> dict:
    return {"PolicyName": "w", "PolicyDocument": {"Statement": statements}}


# Each builder places one unsupported shape at one position, so every copy of every shape check in
# the rule has a case that reaches it (a mutation of any one of them fails a test).
INLINE_UNSUPPORTED = {
    "policy_item_is_another_intrinsic": lambda: [SELECT(WILD_POLICY)],
    "fn_if_over_the_whole_policies_list": lambda: _wrap([WILD_POLICY], "then"),
    "nested_fn_if_policy_then": lambda: [_wrap(_wrap(WILD_POLICY, "then"), "then")],
    "nested_fn_if_policy_else": lambda: [_wrap(_wrap(WILD_POLICY, "then"), "else")],
    "fn_if_policy_document_direct": lambda: [{"PolicyName": "w", "PolicyDocument": _wrap({"Statement": [_stmt("*")]}, "then")}],
    "fn_if_policy_document_then": lambda: [_wrap({"PolicyName": "w", "PolicyDocument": _wrap({"Statement": [_stmt("*")]}, "then")}, "then")],
    "fn_if_policy_document_else": lambda: [_wrap({"PolicyName": "w", "PolicyDocument": _wrap({"Statement": [_stmt("*")]}, "then")}, "else")],
    "fn_if_statement_inside_fn_if_policy_then": lambda: [_wrap(_policy([_wrap(_stmt("*"), "then")]), "then")],
    "fn_if_statement_inside_fn_if_policy_else": lambda: [_wrap(_policy([_wrap(_stmt("*"), "then")]), "else")],
    "nested_fn_if_statement_then": lambda: [_policy([_wrap(_wrap(_stmt("*"), "then"), "then")])],
    "nested_fn_if_statement_else": lambda: [_policy([_wrap(_wrap(_stmt("*"), "then"), "else")])],
    "statement_is_another_intrinsic": lambda: [_policy([SELECT(_stmt("*"))])],
}
STANDALONE_UNSUPPORTED = {
    "fn_if_policy_document": lambda: _wrap({"Statement": [_stmt("*")]}, "then"),
    "nested_fn_if_statement_then": lambda: {"Statement": [_wrap(_wrap(_stmt("*"), "then"), "then")]},
    "nested_fn_if_statement_else": lambda: {"Statement": [_wrap(_wrap(_stmt("*"), "then"), "else")]},
    "statement_is_another_intrinsic": lambda: {"Statement": [SELECT(_stmt("*"))]},
}


@pytest.mark.parametrize("rtype,name", _cases(INLINE_TYPES, INLINE_UNSUPPORTED))
def test_inline_unsupported_shapes_fail_closed(tmp_path, rtype, name):
    doc = _template({"R": {"Type": rtype, "Properties": {"Policies": INLINE_UNSUPPORTED[name]()}}})
    assert_fail(guard(_write(tmp_path, doc)), INLINE_TYPES[rtype], SHAPE)


@pytest.mark.parametrize("rtype,name", _cases(STANDALONE, STANDALONE_UNSUPPORTED))
def test_standalone_unsupported_shapes_fail_closed(tmp_path, rtype, name):
    doc = _template({"P": {"Type": rtype, "Properties": {"PolicyName": "p", "Roles": ["r"],
                                                         "PolicyDocument": STANDALONE_UNSUPPORTED[name]()}}})
    assert_fail(guard(_write(tmp_path, doc)), POLICY_RULE, SHAPE)


INTRINSIC_ACTIONS = {"fn_if_action": {"Fn::If": ["HasExtra", "*", "s3:GetObject"]},
                     "intrinsic_in_action_list": ["s3:GetObject", {"Fn::Sub": "${AWS::Region}"}]}


@pytest.mark.parametrize("rtype,position,shape", _cases(INLINE_TYPES, POSITIONS, INTRINSIC_ACTIONS))
def test_inline_intrinsic_action_fails_closed_in_every_position(tmp_path, rtype, position, shape):
    policy_at, statement_at = position
    assert_fail(guard(_write(tmp_path, _inline(rtype, policy_at, statement_at, INTRINSIC_ACTIONS[shape]))),
                INLINE_TYPES[rtype], SHAPE)


@pytest.mark.parametrize("rtype,statement_at,shape", _cases(STANDALONE, STATEMENT_POSITIONS, INTRINSIC_ACTIONS))
def test_standalone_intrinsic_action_fails_closed_in_every_position(tmp_path, rtype, statement_at, shape):
    assert_fail(guard(_write(tmp_path, _standalone(rtype, statement_at, INTRINSIC_ACTIONS[shape]))),
                POLICY_RULE, SHAPE)


@pytest.mark.parametrize("rtype", INLINE_TYPES)
def test_aws_novalue_statement_is_skipped(tmp_path, rtype):
    doc = _template({"R": {"Type": rtype, "Properties": {"Policies": [_policy([_stmt("s3:GetObject"), NOVALUE])]}}})
    assert_pass(guard(_write(tmp_path, doc)))


def test_a_rules_file_that_does_not_parse_is_not_a_fail(tmp_path):
    """Pins the exit-code contract the assertions above rely on."""
    need("cfn-guard")
    bad = tmp_path / "broken.guard"
    bad.write_text("rule broken {\n  Resources.* {\n")
    r = subprocess.run(["cfn-guard", "validate", "--rules", str(bad), "--data",
                        str(FIXTURES / "iam-role-inline-list-clean.yaml"), "--show-summary", "fail"],
                       capture_output=True, text=True)
    assert r.returncode not in (PASS, FAIL), r.stdout + r.stderr
