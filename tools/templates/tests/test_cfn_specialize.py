"""The CloudFormation specializer: constant-fold a template for fixed parameter values.

Two halves. The unit tests pin each folding rule on a template small enough to read. The
real-source tests pin the contract on the one template the specializer exists for, the generic
S3 source, for every SourceType: nothing SourceType-shaped survives, every resource and output
resolves exactly as the source does for that value (checked by an evaluator written here,
independently of the specializer), cfn-lint and cfn-guard pass, and the parameter set each
per-source template asks for is pinned by name.
"""
from __future__ import annotations

import copy
import itertools
import json
import random
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from tools.templates import cfn_specialize as cs
from tools.templates import lint
from tools.templates.tests.conftest import need

REPO = Path(__file__).resolve().parents[3]
# The generic S3 source moves from cloudformation/ to _snippets/ in Part 1C Task 4. The tests
# follow it, and fail (never skip) when it is in neither place.
_SOURCE_CANDIDATES = [REPO / "templates" / "aws" / "_snippets" / "s3-log-source.yaml",
                      REPO / "templates" / "aws" / "cloudformation" / "s3-log-source.yaml"]
SOURCE_TYPES = ["CloudTrail", "CloudFront", "LoadBalancer", "Route53Resolver",
                "S3AccessLogs", "VPCFlowLogs", "WAF", "GenericS3"]
NOVALUE = {"Ref": "AWS::NoValue"}


def source_path() -> Path:
    for p in _SOURCE_CANDIDATES:
        if p.is_file():
            return p
    pytest.fail(f"the generic S3 source is in none of {[str(p) for p in _SOURCE_CANDIDATES]}")


def y(text: str) -> dict:
    return cs.load(text)


def spec(text: str, **fixed: str) -> dict:
    return cs.specialize(y(text), fixed)


# --------------------------------------------------------------------------------------------
# Loader and dumper
# --------------------------------------------------------------------------------------------

def test_load_turns_short_tags_into_long_form():
    doc = y("""
A: !Ref X
B: !GetAtt R.Arn
C: !Sub "${X}-y"
D: !If [C1, !Ref X, !Ref AWS::NoValue]
E: !Condition C2
F: !Select [0, !Split [",", !Ref L]]
G: !FindInMap [M, !Ref X, K]
""")
    assert doc == {"A": {"Ref": "X"}, "B": {"Fn::GetAtt": "R.Arn"}, "C": {"Fn::Sub": "${X}-y"},
                   "D": {"Fn::If": ["C1", {"Ref": "X"}, NOVALUE]}, "E": {"Condition": "C2"},
                   "F": {"Fn::Select": [0, {"Fn::Split": [",", {"Ref": "L"}]}]},
                   "G": {"Fn::FindInMap": ["M", {"Ref": "X"}, "K"]}}


def test_dump_writes_short_form_tags():
    text = cs.dump({"A": {"Ref": "X"}, "B": {"Fn::GetAtt": "R.Arn"}, "C": {"Fn::GetAtt": ["R", "Arn"]},
                    "D": {"Fn::If": ["C1", {"Fn::Sub": "${X}"}, NOVALUE]}, "E": {"Condition": "C2"},
                    "F": {"Fn::Equals": [{"Fn::FindInMap": ["M", "k", "v"]}, "true"]},
                    "G": {"Fn::Join": ["", ["a", {"Fn::Select": [0, {"Fn::Split": [":", "b"]}]}]]},
                    "H": {"Fn::And": [{"Fn::Not": [{"Condition": "X"}]}, {"Fn::Or": [{"Condition": "Y"},
                                                                                       {"Condition": "Z"}]}]}})
    assert "Fn::" not in text and "Ref:" not in text and "Condition:" not in text
    for tag in ("!Ref", "!GetAtt", "!Sub", "!If", "!Condition", "!Equals", "!FindInMap", "!Join",
                "!Select", "!Split", "!And", "!Not", "!Or"):
        assert tag in text, tag
    assert cs.load(text)["C"] == {"Fn::GetAtt": ["R", "Arn"]}


def test_dump_writes_rule_only_functions_long_form():
    """Rule functions such as Fn::EachMemberEquals have no documented short form; a !EachMemberEquals
    tag would be a guess at what CloudFormation accepts."""
    doc = {"R": {"Fn::Not": [{"Fn::EachMemberEquals": [{"Ref": "L"}, ""]}]},
           "S": {"Fn::Contains": [["a"], {"Ref": "X"}]}}
    text = cs.dump(doc)
    assert "Fn::EachMemberEquals:" in text and "Fn::Contains:" in text
    assert "!EachMemberEquals" not in text and "!Contains" not in text
    assert cs.load(text) == doc


def test_dump_keeps_strings_that_look_like_other_types_quoted():
    doc = {"Version": "2012-10-17", "T": "true", "N": "0", "S": "*", "E": "", "Dash": "per-tenant — copy",
           "Multi": "line one\nline two\n", "Int": 3600, "Bool": True}
    assert cs.load(cs.dump(doc)) == doc
    assert "—" in cs.dump(doc)            # unicode is written as itself, not \u escapes
    assert "Multi: |\n  line one\n  line two\n" in cs.dump(doc)   # multi-line text as a literal block


def test_tagged_scalars_are_written_plain_where_yaml_allows_it():
    doc = {"A": {"Ref": "X"}, "B": {"Fn::GetAtt": "R.Arn"}, "C": {"Fn::Sub": ""}, "D": {"Fn::Sub": "a: b"},
           "E": {"Fn::Sub": "${P}-x"}, "F": [{"Ref": "AWS::NoValue"}, "true", 1], "G": {"Fn::Sub": "#x"}}
    text = cs.dump(doc)
    assert "A: !Ref X\n" in text and "B: !GetAtt R.Arn\n" in text and "E: !Sub ${P}-x\n" in text
    assert "F: [!Ref 'AWS::NoValue', 'true', 1]\n" in text     # ':' is not plain inside [...]
    assert cs.load(text) == doc           # empty, ": " and "#" values stay quoted, so they survive


def test_dump_key_order_is_source_order():
    text = cs.dump(y("Zeta: 1\nAlpha: 2\nMid: {b: 1, a: 2}\n"))
    assert text.index("Zeta") < text.index("Alpha") < text.index("Mid")
    assert text.index("  b: 1") < text.index("  a: 2")


def test_real_source_round_trips():
    doc = cs.load(source_path().read_text(encoding="utf-8"))
    assert cs.load(cs.dump(doc)) == doc


def _plain(x):
    """cfn-lint's loaded nodes as plain values, with its [Res, Attr] GetAtt joined back into the
    "Res.Attr" string the short form wrote (cs.load keeps the string)."""
    if isinstance(x, dict):
        if set(x) == {"Fn::GetAtt"} and isinstance(x["Fn::GetAtt"], list) and all(
                isinstance(i, str) for i in x["Fn::GetAtt"]):
            return {"Fn::GetAtt": ".".join(x["Fn::GetAtt"])}
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_plain(i) for i in x]
    return str(x) if isinstance(x, str) else x


def test_loader_agrees_with_cfn_lint_on_the_real_source():
    """An independent reader of the same file: cfn-lint's own YAML decoder."""
    from cfnlint.decode import cfn_yaml
    path = source_path()
    assert cs.load(path.read_text(encoding="utf-8")) == _plain(cfn_yaml.load(str(path)))


def test_dump_output_is_read_by_cfn_lint_as_the_same_template(tmp_path):
    from cfnlint.decode import cfn_yaml
    doc = cs.load(source_path().read_text(encoding="utf-8"))
    out = tmp_path / "t.yaml"
    out.write_text(cs.dump(doc), encoding="utf-8")
    assert _plain(cfn_yaml.load(str(out))) == doc


# --------------------------------------------------------------------------------------------
# Rule 1: Ref and Fn::Sub
# --------------------------------------------------------------------------------------------

BASE = """
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String, Default: q}
Resources:
"""


def test_ref_to_a_fixed_parameter_becomes_the_literal():
    out = spec(BASE + "  R:\n    Type: X::Y\n    Properties: {A: !Ref P, B: !Ref Q}\n", P="a")
    assert out["Resources"]["R"]["Properties"] == {"A": "a", "B": {"Ref": "Q"}}
    assert "P" not in out["Parameters"] and "Q" in out["Parameters"]


def test_sub_string_substitutes_only_the_fixed_parameter():
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties:\n'
               '      A: !Sub "${Q}-${P}-${!P}-${AWS::Region}-${R.Arn}"\n', P="a")
    assert out["Resources"]["R"]["Properties"]["A"] == {"Fn::Sub": "${Q}-a-${!P}-${AWS::Region}-${R.Arn}"}


def test_sub_with_nothing_left_to_substitute_becomes_a_plain_string():
    # cfn-lint W1020 flags a Sub with no variables; the folded value is the same string.
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties: {A: !Sub "pre-${P}-post"}\n', P="b")
    assert out["Resources"]["R"]["Properties"]["A"] == "pre-b-post"


def test_sub_keeps_a_lone_escape_as_a_sub():
    # "${!P}" means the literal text "${P}"; unwrapping would need unescaping, so it stays a Sub.
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties: {A: !Sub "${P}${!P}"}\n', P="a")
    assert out["Resources"]["R"]["Properties"]["A"] == {"Fn::Sub": "a${!P}"}


def test_a_literal_holding_dollar_brace_is_escaped_when_substituted():
    doc = y("Parameters:\n  P: {Type: String}\nResources:\n  R:\n    Type: X::Y\n"
            "    Properties: {A: !Sub '${P}-${AWS::Region}'}\n")
    out = cs.specialize(doc, {"P": "${x}"})
    assert out["Resources"]["R"]["Properties"]["A"] == {"Fn::Sub": "${!x}-${AWS::Region}"}


def test_sub_list_form_substitutes_the_string_and_folds_the_map():
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties:\n      A: !Sub\n'
               '        - "${P}-${v}-${w}"\n        - v: !Ref P\n          w: !Ref Q\n', P="a")
    # v folded to a literal, so it is inlined; w is still an intrinsic and stays a variable
    assert out["Resources"]["R"]["Properties"]["A"] == {"Fn::Sub": ["a-a-${w}", {"w": {"Ref": "Q"}}]}


def test_sub_map_variable_shadows_the_parameter_of_the_same_name():
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties:\n      A: !Sub\n'
               '        - "${P}-${Q}"\n        - P: !Ref Q\n', P="a")
    assert out["Resources"]["R"]["Properties"]["A"] == {"Fn::Sub": ["${P}-${Q}", {"P": {"Ref": "Q"}}]}


def test_sub_list_form_with_every_variable_inlined_becomes_a_plain_string():
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties:\n      A: !Sub\n'
               '        - "x-${v}"\n        - v: !Select [0, !Split [":", !Sub "${P}"]]\n', P="b")
    assert out["Resources"]["R"]["Properties"]["A"] == "x-b"


def test_select_split_join_fold_only_once_their_input_is_literal():
    out = spec(BASE + '  R:\n    Type: X::Y\n    Properties:\n'
               '      A: !Select [1, !Split [":", !Sub "x:${P}"]]\n'
               '      B: !Join ["-", [!Ref P, z]]\n'
               '      C: !Select [0, !Split [":", "untouched:literal"]]\n', P="a")
    props = out["Resources"]["R"]["Properties"]
    assert props["A"] == "a" and props["B"] == "a-z"
    # rule 7: an expression that never depended on P is left exactly as written
    assert props["C"] == {"Fn::Select": [0, {"Fn::Split": [":", "untouched:literal"]}]}


def test_commadelimitedlist_ref_becomes_a_list():
    doc = y("Parameters:\n  L: {Type: CommaDelimitedList}\nResources:\n  R:\n    Type: X::Y\n"
            "    Properties: {A: !Ref L, B: !Select [1, !Ref L]}\n")
    out = cs.specialize(doc, {"L": "x,y"})
    assert out["Resources"]["R"]["Properties"] == {"A": ["x", "y"], "B": "y"}


# --------------------------------------------------------------------------------------------
# Rule 2: Fn::FindInMap
# --------------------------------------------------------------------------------------------

MAPPED = """
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String, Default: k}
Mappings:
  M:
    a: {k: va, n: na}
    b: {k: vb, n: nb}
  Other:
    x: {y: z}
Resources:
  R:
    Type: X::Y
    Properties:
      A: !FindInMap [M, !Ref P, k]
      B: !FindInMap [Other, x, y]
"""


def test_findinmap_with_a_literal_key_becomes_the_value_and_the_unused_mapping_goes():
    out = spec(MAPPED, P="b")
    assert out["Resources"]["R"]["Properties"]["A"] == "vb"
    assert set(out["Mappings"]) == {"Other"}
    # rule 7: a FindInMap that never depended on P is left alone, so its mapping stays
    assert out["Resources"]["R"]["Properties"]["B"] == {"Fn::FindInMap": ["Other", "x", "y"]}


def test_findinmap_with_a_non_literal_key_keeps_the_mapping():
    out = spec(MAPPED.replace("A: !FindInMap [M, !Ref P, k]", "A: !FindInMap [M, !Ref P, !Ref Q]"), P="a")
    assert out["Resources"]["R"]["Properties"]["A"] == {"Fn::FindInMap": ["M", "a", {"Ref": "Q"}]}
    assert "M" in out["Mappings"]


def test_mappings_section_goes_when_it_empties():
    out = spec(MAPPED.replace("      B: !FindInMap [Other, x, y]\n", "")
               .replace("  Other:\n    x: {y: z}\n", ""), P="a")
    assert "Mappings" not in out


# --------------------------------------------------------------------------------------------
# Rules 3 and 4: conditions
# --------------------------------------------------------------------------------------------

CONDS = """
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String, Default: "x"}
Mappings:
  M:
    a: {Flag: "true"}
    b: {Flag: "false"}
Conditions:
  IsA: !Equals [!Ref P, a]
  QIsX: !Equals [!Ref Q, "x"]
  AAndQ: !And [!Condition IsA, !Condition QIsX]
  NotA: !Not [!Condition IsA]
  AOrQ: !Or [!Condition IsA, !Condition QIsX]
  ByMap: !Equals [!FindInMap [M, !Ref P, Flag], "true"]
Resources:
  OnlyA:
    Type: X::Y
    Condition: IsA
    Properties: {V: !If [AAndQ, yes-a-q, not-a-q]}
  OnlyB:
    Type: X::Y
    Condition: NotA
  Mixed:
    Type: X::Y
    Condition: AOrQ
    Properties:
      L:
        - !If [IsA, from-a, !Ref AWS::NoValue]
        - !If [NotA, from-b, !Ref AWS::NoValue]
        - keep
      M: !If [ByMap, mapped, unmapped]
      N: !If [NotA, gone, !Ref AWS::NoValue]
Outputs:
  OutA:
    Condition: IsA
    Value: !Ref OnlyA
  OutB:
    Condition: NotA
    Value: !Ref OnlyB
"""


def test_constant_true_condition_is_removed_and_its_references_chosen():
    out = spec(CONDS, P="a")
    # IsA, NotA, AOrQ and ByMap fold to constants; AAndQ = And(true, QIsX) keeps its name and
    # takes QIsX's definition, after which nothing references QIsX and it goes
    assert out["Conditions"] == {"AAndQ": {"Fn::Equals": [{"Ref": "Q"}, "x"]}}
    r = out["Resources"]
    assert "Condition" not in r["OnlyA"] and "Condition" not in r["Mixed"]
    assert r["OnlyA"]["Properties"]["V"] == {"Fn::If": ["AAndQ", "yes-a-q", "not-a-q"]}
    assert r["Mixed"]["Properties"] == {"L": ["from-a", "keep"], "M": "mapped"}
    assert "OutA" in out["Outputs"] and "Condition" not in out["Outputs"]["OutA"]


def test_constant_false_condition_removes_resources_and_outputs():
    out = spec(CONDS, P="b")
    r = out["Resources"]
    assert "OnlyA" not in r and "OutA" not in out["Outputs"]
    assert "Condition" not in r["OnlyB"] and "Condition" not in out["Outputs"]["OutB"]
    # AOrQ = Or(false, QIsX) -> QIsX: Mixed keeps a condition, under the name it always had
    assert r["Mixed"]["Condition"] == "AOrQ"
    assert out["Conditions"] == {"AOrQ": {"Fn::Equals": [{"Ref": "Q"}, "x"]}}
    assert r["Mixed"]["Properties"] == {"L": ["from-b", "keep"], "M": "unmapped", "N": "gone"}


def test_a_condition_that_folds_to_another_condition_keeps_its_name():
    # A top-level condition must be an Fn:: function, so And(true, QIsX) is written as QIsX's body.
    src = CONDS.replace("Properties: {V: !If [AAndQ, yes-a-q, not-a-q]}",
                        "Properties: {V: !If [AAndQ, yes-a-q, not-a-q]}\n  UsesAAndQ:\n"
                        "    Type: X::Y\n    Condition: AAndQ\n  UsesQIsX:\n    Type: X::Y\n"
                        "    Condition: QIsX")
    out = spec(src, P="a")
    assert out["Resources"]["UsesAAndQ"]["Condition"] == "AAndQ"
    # QIsX is still used, so both stay: AAndQ as a copy of QIsX's definition
    assert out["Conditions"] == {"QIsX": {"Fn::Equals": [{"Ref": "Q"}, "x"]},
                                 "AAndQ": {"Fn::Equals": [{"Ref": "Q"}, "x"]}}


def test_and_or_with_several_survivors_keep_the_function():
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String}
  S: {Type: String}
Conditions:
  QC: !Equals [!Ref Q, "1"]
  SC: !Equals [!Ref S, "1"]
  All: !And [!Condition QC, !Condition SC, !Equals [!Ref P, a]]
  Any: !Or [!Condition QC, !Condition SC, !Equals [!Ref P, b]]
Resources:
  R1: {Type: X::Y, Condition: All}
  R2: {Type: X::Y, Condition: Any}
""")
    out = cs.specialize(doc, {"P": "a"})
    assert out["Conditions"]["All"] == {"Fn::And": [{"Condition": "QC"}, {"Condition": "SC"}]}
    assert out["Conditions"]["Any"] == {"Fn::Or": [{"Condition": "QC"}, {"Condition": "SC"}]}


def test_or_with_a_true_member_and_and_with_a_false_member_are_constants():
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String}
Conditions:
  QC: !Equals [!Ref Q, "1"]
  AnyTrue: !Or [!Condition QC, !Equals [!Ref P, a]]
  AllFalse: !And [!Condition QC, !Equals [!Ref P, b]]
Resources:
  R1: {Type: X::Y, Condition: AnyTrue}
  R2: {Type: X::Y, Condition: AllFalse}
  R3: {Type: X::Y, Condition: QC}
""")
    out = cs.specialize(doc, {"P": "a"})
    assert "R2" not in out["Resources"] and "Condition" not in out["Resources"]["R1"]
    assert set(out["Conditions"]) == {"QC"}


def test_conditions_section_goes_when_it_empties():
    doc = y("Parameters:\n  P: {Type: String, AllowedValues: [a, b]}\nConditions:\n  C: !Equals [!Ref P, a]\n"
            "Resources:\n  R: {Type: X::Y, Condition: C}\n")
    assert "Conditions" not in cs.specialize(doc, {"P": "a"})


def test_iam_condition_key_is_not_a_template_condition():
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
Conditions:
  IsA: !Equals [!Ref P, a]
Resources:
  R:
    Type: AWS::IAM::Policy
    Properties:
      PolicyDocument:
        Statement:
          - Effect: Allow
            Action: s3:GetObject
            Resource: "*"
            Condition: {StringEquals: {"aws:SourceAccount": !Ref P}}
          - !If [IsA, {Effect: Allow, Action: s3:PutObject, Resource: "*"}, !Ref AWS::NoValue]
""")
    st = cs.specialize(doc, {"P": "b"})["Resources"]["R"]["Properties"]["PolicyDocument"]["Statement"]
    assert st == [{"Effect": "Allow", "Action": "s3:GetObject", "Resource": "*",
                   "Condition": {"StringEquals": {"aws:SourceAccount": "b"}}}]


def test_nested_if_folds_through_to_novalue_and_drops_the_key():
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String}
Conditions:
  IsA: !Equals [!Ref P, a]
  QC: !Equals [!Ref Q, "1"]
Resources:
  R:
    Type: X::Y
    Properties:
      A: !If [IsA, !If [QC, x, y], !Ref AWS::NoValue]
      B: !If [QC, !If [IsA, x, !Ref AWS::NoValue], z]
""")
    props = cs.specialize(doc, {"P": "b"})["Resources"]["R"]["Properties"]
    assert props == {"B": {"Fn::If": ["QC", NOVALUE, "z"]}}


# --------------------------------------------------------------------------------------------
# Rule 5: parameters, metadata and Rules
# --------------------------------------------------------------------------------------------

PRUNE = """
Metadata:
  AWS::CloudFormation::Interface:
    ParameterGroups:
      - Label: {default: Pick}
        Parameters: [P, Keep]
      - Label: {default: A only}
        Parameters: [AOnly]
      - Label: {default: Unused already}
        Parameters: [Idle]
    ParameterLabels:
      P: {default: p}
      AOnly: {default: a-only}
      Keep: {default: keep}
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  AOnly: {Type: String, Default: ""}
  Keep: {Type: String, Default: k}
  Idle: {Type: String, Default: i}
  RuleOnly: {Type: String, Default: ""}
Conditions:
  IsA: !Equals [!Ref P, a]
Rules:
  ARule:
    RuleCondition: !Equals [!Ref P, a]
    Assertions:
      - Assert: !Not [!Equals [!Ref RuleOnly, ""]]
        AssertDescription: needed for a
  KeepRule:
    RuleCondition: !Equals [!Ref Keep, x]
    Assertions:
      - Assert: !Not [!Equals [!Ref Keep, ""]]
        AssertDescription: always
  MixedRule:
    Assertions:
      - Assert: !Equals [!Ref P, a]
        AssertDescription: P must be a
      - Assert: !Not [!Equals [!Ref Keep, ""]]
        AssertDescription: keep set
Resources:
  R:
    Type: X::Y
    Condition: IsA
    Properties: {V: !Ref AOnly}
  S:
    Type: X::Y
    Properties: {V: !Ref Keep}
"""


def test_parameters_only_the_removed_branch_used_are_removed_with_their_metadata():
    out = spec(PRUNE.replace("      - Assert: !Equals [!Ref P, a]\n        AssertDescription: P must be a\n", ""),
               P="b")
    assert set(out["Parameters"]) == {"Keep", "Idle"}     # Idle was never referenced: rule 7 keeps it
    iface = out["Metadata"]["AWS::CloudFormation::Interface"]
    assert iface["ParameterGroups"] == [{"Label": {"default": "Pick"}, "Parameters": ["Keep"]},
                                        {"Label": {"default": "Unused already"}, "Parameters": ["Idle"]}]
    assert iface["ParameterLabels"] == {"Keep": {"default": "keep"}}


def test_rule_whose_condition_folds_false_is_removed_true_becomes_unconditional():
    src = PRUNE.replace("      - Assert: !Equals [!Ref P, a]\n        AssertDescription: P must be a\n", "")
    assert "ARule" not in spec(src, P="b")["Rules"]
    out = spec(src, P="a")
    assert out["Rules"]["ARule"] == {"Assertions": [{"Assert": {"Fn::Not": [{"Fn::Equals": [
        {"Ref": "RuleOnly"}, ""]}]}, "AssertDescription": "needed for a"}]}
    assert "RuleOnly" in out["Parameters"] and "AOnly" in out["Parameters"]


def test_an_assertion_that_folds_true_is_dropped():
    out = spec(PRUNE, P="a")
    assert out["Rules"]["MixedRule"]["Assertions"] == [
        {"Assert": {"Fn::Not": [{"Fn::Equals": [{"Ref": "Keep"}, ""]}]}, "AssertDescription": "keep set"}]


def test_an_assertion_that_folds_false_refuses_the_value():
    with pytest.raises(ValueError, match="MixedRule"):
        spec(PRUNE, P="b")


def test_a_condition_referenced_from_a_rule_is_folded_or_kept():
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Q: {Type: String}
Conditions:
  IsA: !Equals [!Ref P, a]
  QC: !Equals [!Ref Q, "1"]
Rules:
  ByConst:
    RuleCondition: !And [!Condition IsA, !Condition QC]
    Assertions:
      - Assert: !Not [!Equals [!Ref Q, ""]]
Resources:
  R: {Type: X::Y}
""")
    assert "Rules" not in cs.specialize(doc, {"P": "b"})       # And(false, QC): the rule never applies
    out = cs.specialize(doc, {"P": "a"})                        # And(true, QC) -> QC, which stays
    assert out["Rules"]["ByConst"]["RuleCondition"] == {"Condition": "QC"}
    assert out["Conditions"] == {"QC": {"Fn::Equals": [{"Ref": "Q"}, "1"]}}


def test_rules_section_goes_when_it_empties():
    doc = y("Parameters:\n  P: {Type: String, AllowedValues: [a, b]}\n  Q: {Type: String}\nRules:\n  R1:\n"
            "    RuleCondition: !Equals [!Ref P, a]\n    Assertions:\n      - Assert: !Equals [!Ref Q, x]\n"
            "Resources:\n  R: {Type: X::Y}\n")
    assert "Rules" not in cs.specialize(doc, {"P": "b"})


# --------------------------------------------------------------------------------------------
# Rule 6: fixed point, DependsOn
# --------------------------------------------------------------------------------------------

def test_removal_cascades_to_a_fixed_point():
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
  Deep: {Type: String, Default: d}
Conditions:
  IsA: !Equals [!Ref P, a]
  Chain1: !And [!Condition IsA, !Equals [!Ref Deep, d]]
  Chain2: !Or [!Condition Chain1, !Equals [!Ref P, a]]
  UsesDeep: !Equals [!Ref Deep, "x"]
Resources:
  Producer:
    Type: X::Y
    Condition: Chain2
    Properties: {V: !If [UsesDeep, !Ref Deep, n]}
  Consumer:
    Type: X::Y
    DependsOn: [Producer, Other]
    Properties: {V: !If [Chain2, !GetAtt Producer.Arn, !Ref AWS::NoValue]}
  Single:
    Type: X::Y
    DependsOn: Producer
  Other:
    Type: X::Y
""")
    out = cs.specialize(doc, {"P": "b"})
    assert set(out["Resources"]) == {"Consumer", "Single", "Other"}
    assert out["Resources"]["Consumer"] == {"Type": "X::Y", "DependsOn": ["Other"], "Properties": {}}
    assert out["Resources"]["Single"] == {"Type": "X::Y"}
    assert "Conditions" not in out and "Parameters" not in out     # emptied sections go


def test_a_dangling_reference_is_an_error_not_an_output():
    # Producer goes, yet an unconditional property still names it: the source was only valid
    # because the reference sat under a condition the source never tied to Producer's.
    doc = y("""
Parameters:
  P: {Type: String, AllowedValues: [a, b]}
Conditions:
  IsA: !Equals [!Ref P, a]
Resources:
  Producer: {Type: X::Y, Condition: IsA}
  Consumer:
    Type: X::Y
    Properties: {V: !GetAtt Producer.Arn, W: !Sub "${Producer.Arn}", X: !Ref Producer}
""")
    with pytest.raises(ValueError, match="Producer"):
        cs.specialize(doc, {"P": "b"})


# --------------------------------------------------------------------------------------------
# Rule 7 and the interface contract
# --------------------------------------------------------------------------------------------

def test_specialize_does_not_mutate_its_input():
    doc = y(CONDS)
    before = copy.deepcopy(doc)
    cs.specialize(doc, {"P": "a"})
    assert doc == before


def test_nothing_fixed_changes_nothing():
    doc = cs.load(source_path().read_text(encoding="utf-8"))
    assert cs.specialize(doc, {}) == doc


def test_untouched_parts_are_unchanged_including_the_sources_own_novalue():
    src = y(CONDS)
    out = cs.specialize(src, {"P": "a"})
    # ByMap and IsA depended on P; QIsX's definition did not and reaches AAndQ unchanged
    assert out["Conditions"]["AAndQ"] == src["Conditions"]["QIsX"]
    doc = y(BASE + "  R:\n    Type: X::Y\n    Properties:\n      A: !If [C, x, !Ref AWS::NoValue]\n"
            "      B: [!Ref AWS::NoValue, !Ref P]\n      C: !Select [0, [x]]\n"
            "Conditions:\n  C: !Equals [!Ref Q, q]\n")
    props = cs.specialize(doc, {"P": "a"})["Resources"]["R"]["Properties"]
    assert props == {"A": {"Fn::If": ["C", "x", NOVALUE]}, "B": [NOVALUE, "a"],
                     "C": {"Fn::Select": [0, ["x"]]}}


def test_specializing_in_two_steps_is_specializing_once():
    both = spec(CONDS, P="a", Q="x")
    assert cs.specialize(spec(CONDS, P="a"), {"Q": "x"}) == both
    assert cs.specialize(spec(CONDS, Q="x"), {"P": "a"}) == both
    assert set(both["Resources"]) == {"OnlyA", "Mixed"} and "Conditions" not in both


def test_unknown_parameter_is_refused():
    with pytest.raises(ValueError, match="Nope"):
        spec(BASE + "  R: {Type: X::Y}\n", Nope="x")


def test_a_value_outside_allowedvalues_is_refused():
    with pytest.raises(ValueError, match="AllowedValues"):
        spec(BASE + "  R: {Type: X::Y}\n", P="c")


def test_a_value_failing_allowedpattern_is_refused():
    doc = y("Parameters:\n  P: {Type: String, AllowedPattern: '^[a-z]+$'}\nResources:\n  R: {Type: X::Y}\n")
    with pytest.raises(ValueError, match="AllowedPattern"):
        cs.specialize(doc, {"P": "UPPER"})


# --------------------------------------------------------------------------------------------
# The real source, for every SourceType
# --------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def source() -> dict:
    return cs.load(source_path().read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def specialized(source) -> dict[str, dict]:
    return {st: cs.specialize(source, {"SourceType": st}) for st in SOURCE_TYPES}


def test_sourcetype_allowed_values_are_the_eight(source):
    assert source["Parameters"]["SourceType"]["AllowedValues"] == SOURCE_TYPES


def _walk(node, path=""):
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}/{i}")


@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_no_sourcetype_reference_survives(specialized, st):
    out = specialized[st]
    bad = _leftovers(out)
    assert not bad, bad
    assert "SourceType" not in out["Parameters"]
    assert "SourceConfig" not in out.get("Mappings", {})
    iface = out["Metadata"]["AWS::CloudFormation::Interface"]
    assert all("SourceType" not in g["Parameters"] for g in iface["ParameterGroups"])
    assert "SourceType" not in iface["ParameterLabels"]


# ---- an evaluator, written independently of the specializer ---------------------------------
#
# It resolves a template for one complete parameter assignment the way CloudFormation would
# before creating anything: conditions evaluated, Fn::If chosen, AWS::NoValue dropped, parameter
# Refs and ${Param} in Fn::Sub replaced, FindInMap/Select/Split/Join on literals computed, and
# conditional resources and outputs dropped. Resource references, GetAtt and pseudo parameters
# stay symbolic. It shares no code with cfn_specialize: agreement between the two is evidence.

_DROP = object()


class Resolver:
    def __init__(self, doc: dict):
        self.doc = doc
        self.params = doc.get("Parameters") or {}

    def _param(self, name, P):
        t = str(self.params[name].get("Type", "String"))
        v = P[name]
        return v.split(",") if (t == "CommaDelimitedList" or "List<" in t) else v

    def _sub(self, s, P, local):
        def rep(m):
            name = m.group(1)
            if name.startswith("!"):
                return m.group(0)
            if name in local:
                val = local[name]
            elif name in self.params:
                val = self._param(name, P)
            else:
                return m.group(0)
            if not isinstance(val, str):
                return m.group(0)
            return val.replace("${", "${!")
        out = re.sub(r"\$\{([^}]*)\}", rep, s)
        return out if "${" in out else out

    def ev(self, x, P, cache):
        if isinstance(x, dict) and len(x) == 1:
            (k, v), = x.items()
            if k == "Ref":
                if v == "AWS::NoValue":
                    return _DROP
                return self._param(v, P) if v in self.params else x
            if k == "Condition":
                return self.cond(v, P, cache)
            if k == "Fn::Equals":
                a, b = (self.ev(i, P, cache) for i in v)
                norm = lambda z: ("true" if z else "false") if isinstance(z, bool) else str(z)  # noqa: E731
                return norm(a) == norm(b)
            if k == "Fn::Not":
                return not self.ev(v[0], P, cache)
            if k == "Fn::And":
                return all(self.ev(i, P, cache) for i in v)
            if k == "Fn::Or":
                return any(self.ev(i, P, cache) for i in v)
            if k == "Fn::If":
                return self.ev(v[1] if self.cond(v[0], P, cache) else v[2], P, cache)
            if k == "Fn::FindInMap":
                m, a, b = (self.ev(i, P, cache) for i in v)
                if all(isinstance(i, str) for i in (m, a, b)):
                    return copy.deepcopy(self.doc["Mappings"][m][a][b])
                return {k: [m, a, b]}
            if k == "Fn::Split":
                d, s = (self.ev(i, P, cache) for i in v)
                return s.split(d) if isinstance(s, str) else {k: [d, s]}
            if k == "Fn::Select":
                i, lst = (self.ev(j, P, cache) for j in v)
                if isinstance(lst, list) and all(isinstance(e, str) for e in lst):
                    return lst[int(i)]
                return {k: [i, lst]}
            if k == "Fn::EachMemberEquals":       # a rule function: every member of the list equals the string
                lst, want = (self.ev(j, P, cache) for j in v)
                return isinstance(lst, list) and all(e == want for e in lst)
            if k == "Fn::Join":
                d, lst = (self.ev(j, P, cache) for j in v)
                if isinstance(lst, list) and all(isinstance(e, str) for e in lst):
                    return d.join(lst)
                return {k: [d, lst]}
            if k == "Fn::Sub":
                if isinstance(v, str):
                    s, local = v, {}
                else:
                    s, local = v[0], self.ev(v[1], P, cache)
                out = self._sub(s, P, local)
                rest = {n: val for n, val in local.items() if not isinstance(val, str)}
                if "${" not in out:
                    return out
                return {k: [out, rest]} if rest else {k: out}
        if isinstance(x, dict):
            out = {}
            for k, v in x.items():
                r = self.ev(v, P, cache)
                if r is not _DROP:
                    out[k] = r
            return out
        if isinstance(x, list):
            return [r for r in (self.ev(i, P, cache) for i in x) if r is not _DROP]
        return x

    def cond(self, name, P, cache):
        if name not in cache:
            cache[name] = bool(self.ev(self.doc["Conditions"][name], P, cache))
        return cache[name]

    def resolve(self, P) -> dict:
        cache: dict = {}
        out = {}
        for sec in ("Resources", "Outputs"):
            for lid, body in (self.doc.get(sec) or {}).items():
                c = body.get("Condition")
                if c is not None and not self.cond(c, P, cache):
                    continue
                out[f"{sec}/{lid}"] = self.ev({k: v for k, v in body.items() if k != "Condition"}, P, cache)
        return out

    def rules_ok(self, P) -> bool:
        cache: dict = {}
        for r in (self.doc.get("Rules") or {}).values():
            if "RuleCondition" in r and not self.ev(r["RuleCondition"], P, cache):
                continue
            if not all(self.ev(a["Assert"], P, cache) for a in r["Assertions"]):
                return False
        return True


# Candidate values per parameter: every AllowedValue, else blank and a realistic value.
_VALUES = {
    "AbstractPrincipalArn": ["", "111122223333", "arn:aws:iam::111122223333:role/abstract"],
    "ExternalId": ["", "ext-123"],
    "PermissionsBoundaryArn": ["", "arn:aws:iam::111122223333:policy/boundary"],
    "BucketName": ["", "my-log-bucket"],
    "LogPrefix": ["", "AWSLogs/"],
    "ExistingQueueArn": ["", "arn:aws:sqs:us-east-1:111122223333:q"],
    "ExistingQueueUrl": ["", "https://sqs.us-east-1.amazonaws.com/111122223333/q"],
    "SubscriptionEmail": ["", "ops@example.com"],
    "ExistingKmsKeyArn": ["", "arn:aws:kms:us-east-1:111122223333:key/k"],
    "SourceArnCondition": ["", "arn:aws:cloudtrail:us-east-1:111122223333:trail/t"],
    "LogDeliveryPrincipalOverride": ["", "delivery.logs.amazonaws.com"],
    "CtOrganizationId": ["", "o-abcdefghij"],
    "VpcFlowResourceId": ["", "vpc-0123456789abcdef0"],
    "VpcFlowLogFormat": ["", "${version} ${account-id}"],
    "WafWebAclArn": ["", "arn:aws:wafv2:us-east-1:111122223333:regional/webacl/w/1"],
    # Three values: none, two, and eleven, so every one of the ten associations is instantiated and the
    # eleventh VPC shows the cap.
    "Route53VpcIds": ["", "vpc-1,vpc-2", ",".join(f"vpc-{i}" for i in range(1, 12))],
    "AlarmEmail": ["", "alarms@example.com"],
    "LogRetentionDays": ["0", "365"],
    # Every parameter takes two values (test_the_grid_varies_every_parameter): with one, a
    # specializer that wrote that value in as a literal would agree with the source everywhere.
    # Each second value is legal for the parameter's AllowedPattern or MinValue/MaxValue.
    "NamePrefix": ["abstract", "acme-logs"],
    "MaxSessionDurationSeconds": ["3600", "7200"],
    "NoncurrentRetentionDays": ["30", "90"],
    "QueueVisibilityTimeoutSeconds": ["900", "300"],
    "MessageRetentionSeconds": ["345600", "1209600"],
    "DlqMaxReceiveCount": ["5", "10"],
    "DlqAlarmThreshold": ["1", "5"],
    "QueueAgeAlarmSeconds": ["3600", "600"],
}


def _candidates(doc: dict) -> dict[str, list[str]]:
    out = {}
    for n, p in doc["Parameters"].items():
        if n == "SourceType":
            continue
        if "AllowedValues" in p:
            out[n] = [str(v) for v in p["AllowedValues"]]
        elif n in _VALUES:
            out[n] = _VALUES[n]
        else:
            out[n] = [str(p["Default"])]
    return out


def _assignments(doc: dict, n: int, seed: int) -> list[dict[str, str]]:
    """Every value of every parameter, each against a random background, plus n random
    assignments: a seeded sample, so the run is the same every time."""
    cands = _candidates(doc)
    rng = random.Random(seed)
    rand = lambda: {k: rng.choice(v) for k, v in cands.items()}  # noqa: E731
    out = []
    for k, vals in cands.items():
        for v in vals:
            for _ in range(4):
                a = rand()
                a[k] = v
                out.append(a)
    out += [rand() for _ in range(n)]
    return out


@pytest.fixture(scope="module")
def grid(source) -> list[dict[str, str]]:
    return _assignments(source, n=2500, seed=20261005)


def _equivalence(source: dict, out: dict, st: str, grid) -> dict:
    """Resolve source (SourceType=st) and out over the grid; return coverage counts, asserting
    equal Rule verdicts and equal resolved Resources/Outputs on every allowed assignment."""
    rs, ro = Resolver(source), Resolver(out)
    present: dict[str, int] = {}
    allowed = 0
    for a in grid:
        P = dict(a, SourceType=st)
        ok_s, ok_o = rs.rules_ok(P), ro.rules_ok(P)
        assert ok_s == ok_o, (st, "Rule verdicts differ", {k: v for k, v in a.items() if v})
        resolved_s = rs.resolve(P)
        for k in resolved_s:
            present[k] = present.get(k, 0) + 1
        if not ok_s:
            continue
        allowed += 1
        resolved_o = ro.resolve(P)
        if resolved_s != resolved_o:
            diff = sorted(k for k in set(resolved_s) | set(resolved_o) if resolved_s.get(k) != resolved_o.get(k))
            pytest.fail(f"{st}: {diff} resolve differently for {json.dumps(a, sort_keys=True)}")
    return {"allowed": allowed, "present": present}


@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_specialize_preserves_identity(source, specialized, grid, st):
    out = specialized[st]
    # 1. every logical id in the output exists in the source with the same Type
    for sec in ("Resources", "Outputs"):
        for lid, body in out.get(sec, {}).items():
            assert lid in source[sec], (st, sec, lid)
            if sec == "Resources":
                assert body["Type"] == source[sec][lid]["Type"], (st, lid)
    # 2. resolved over the grid, every resource and output is identical to the source's for st,
    #    which covers every physical name (BucketName, QueueName, RoleName, ...) and every body
    cov = _equivalence(source, out, st, grid)
    assert cov["allowed"] > 300, cov["allowed"]
    for sec in ("Resources", "Outputs"):
        for lid in source[sec]:
            key = f"{sec}/{lid}"
            if lid in out.get(sec, {}):
                # 3. every surviving id was actually instantiated by some assignment
                assert cov["present"].get(key, 0) > 0, (st, key, "kept but never instantiated")
            else:
                # 4. every dropped id is one the source never instantiates for st
                assert cov["present"].get(key, 0) == 0, (st, key, "dropped but the source creates it")


def _names(node) -> set[str]:
    """Every Ref/condition/mapping/Sub-variable name a body mentions, by a plain text scan."""
    text = json.dumps(node)
    return set(re.findall(r'"(?:Ref|Condition)": "([^"]+)"', text)) | set(re.findall(r"\$\{([^}!.]+)", text)) \
        | set(re.findall(r'"Fn::If": \["([^"]+)"', text)) | set(re.findall(r'"Fn::FindInMap": \["([^"]+)"', text))


@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_what_does_not_depend_on_sourcetype_is_untouched(source, specialized, st):
    """Rule 7 on the real source: a resource or output that names neither SourceType, nor the
    SourceConfig mapping, nor a condition whose definition changed or went, comes out identical."""
    out = specialized[st]
    changed = {n for n, body in source["Conditions"].items() if out.get("Conditions", {}).get(n) != body}
    tainted = {"SourceType", "SourceConfig"} | changed
    untouched = 0
    for sec in ("Resources", "Outputs"):
        for lid, body in source[sec].items():
            if _names(body) & tainted:
                continue
            assert out[sec][lid] == body, (st, sec, lid)
            untouched += 1
    assert untouched >= 5, untouched


def test_the_equivalence_check_catches_a_planted_fault(source, grid):
    """Positive control: one wrong branch in one resource must fail the check."""
    out = copy.deepcopy(cs.specialize(source, {"SourceType": "VPCFlowLogs"}))
    q = out["Resources"]["NotificationQueue"]["Properties"]
    q["SqsManagedSseEnabled"]["Fn::If"][1], q["SqsManagedSseEnabled"]["Fn::If"][2] = (
        q["SqsManagedSseEnabled"]["Fn::If"][2], q["SqsManagedSseEnabled"]["Fn::If"][1])
    with pytest.raises(pytest.fail.Exception, match="NotificationQueue"):
        _equivalence(source, out, "VPCFlowLogs", grid)


def test_the_equivalence_check_catches_a_missed_sub_variable(source, grid):
    out = copy.deepcopy(cs.specialize(source, {"SourceType": "WAF"}))
    out["Resources"]["DeadLetterQueue"]["Properties"]["QueueName"] = {"Fn::Sub": "${NamePrefix}-Waf-dlq"}
    with pytest.raises(pytest.fail.Exception, match="DeadLetterQueue"):
        _equivalence(source, out, "WAF", grid)


def test_the_equivalence_check_catches_a_parameter_folded_to_its_default(source, grid):
    """Positive control for the grid itself: a specializer that wrote a NON-fixed parameter's
    default into a physical name would agree with the source on every assignment that uses the
    default, so the grid must vary every parameter, NamePrefix included."""
    out = copy.deepcopy(cs.specialize(source, {"SourceType": "GenericS3"}))
    out["Resources"]["NotificationQueue"]["Properties"]["QueueName"] = "abstract-GenericS3-queue"
    with pytest.raises(pytest.fail.Exception, match="NotificationQueue"):
        _equivalence(source, out, "GenericS3", grid)


def test_the_grid_varies_every_parameter(source):
    single = sorted(n for n, vals in _candidates(source).items() if len(set(vals)) < 2)
    assert not single, f"parameters the equivalence grid never varies: {single}"


def _leftovers(out: dict) -> list[str]:
    """Every path in a specialized document that still depends on SourceType."""
    bad = []
    for path, node in _walk(out):
        if isinstance(node, dict) and node.get("Ref") == "SourceType":
            bad.append(path)
        if isinstance(node, str) and re.search(r"\$\{\s*SourceType\s*\}", node):
            bad.append(path)
        if isinstance(node, dict) and "Fn::FindInMap" in node and node["Fn::FindInMap"][0] == "SourceConfig":
            bad.append(path)
    return bad


def test_the_leftover_walk_names_each_planted_path(source):
    """Positive control for test_no_sourcetype_reference_survives: each shape the Review Focus
    names, planted into a specialized document, is reported with its path."""
    out = copy.deepcopy(cs.specialize(source, {"SourceType": "WAF"}))
    props = out["Resources"]["NotificationQueue"]["Properties"]
    props["J"] = {"Fn::Join": ["-", ["a", {"Ref": "SourceType"}]]}
    props["S"] = {"Fn::Sub": ["${x}", {"x": {"Fn::Sub": "${SourceType}"}}]}
    props["M"] = {"Fn::FindInMap": ["SourceConfig", {"Ref": "AuthMode"}, "Acl"]}
    assert _leftovers(out) == ["/Resources/NotificationQueue/Properties/J/Fn::Join/1/1",
                               "/Resources/NotificationQueue/Properties/S/Fn::Sub/1/x/Fn::Sub",
                               "/Resources/NotificationQueue/Properties/M"]


# S3 bucket naming: 3-63 characters of lowercase letters, digits, hyphens and dots, starting and
# ending with a letter or digit. https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html
_S3_BUCKET_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")


@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_auto_bucket_name_is_a_name_s3_accepts(specialized, st):
    """The auto-generated LogBucket name, for the default NamePrefix and the longest-named
    commercial Region, is a legal S3 bucket name. Red on 251967c, whose slug was the mixed-case
    SourceType ("abstract-CloudTrail-..."). Only the default prefix is checked: a 32-character
    NamePrefix with route53resolver exceeds 63 characters, a pre-existing limit outside Task 2."""
    P = {n: str(p.get("Default", "")) for n, p in specialized[st]["Parameters"].items()}
    P.update(BucketMode="CreateNew", BucketName="", NamePrefix="abstract")
    bucket = Resolver(specialized[st]).resolve(P)["Resources/LogBucket"]
    name = bucket["Properties"]["BucketName"]["Fn::Sub"]
    name = name.replace("${AWS::AccountId}", "111122223333").replace("${AWS::Region}", "ap-southeast-5")
    assert _S3_BUCKET_NAME.fullmatch(name), (st, name)


# The four parameter families only one SourceType uses. Everything else is "common", minus what
# a SourceType's constants make dead: NotificationPath for CloudTrail, whose three consumers
# (UseSns, S3EventToSqs, S3EventToSns) are all constant once IsCloudTrail is true.
CT = ["CtIsMultiRegion", "CtIncludeGlobalServiceEvents", "CtIsOrganizationTrail", "CtOrganizationId",
      "CtIncludeManagementEvents", "CtManagementReadWriteType", "CtIncludeS3DataEvents",
      "CtIncludeLambdaDataEvents", "CtEnableInsights", "CtEnableLogFileValidation"]
VPC = ["VpcFlowResourceType", "VpcFlowResourceId", "VpcFlowTrafficType", "VpcFlowMaxAggregationInterval",
       "VpcFlowLogFormat"]
FAMILIES = set(CT) | set(VPC) | {"WafWebAclArn", "Route53VpcIds"}


def _expected_params(source: dict, st: str) -> set[str]:
    common = set(source["Parameters"]) - {"SourceType"} - FAMILIES
    extra = {"CloudTrail": set(CT), "VPCFlowLogs": set(VPC), "WAF": {"WafWebAclArn"},
             "Route53Resolver": {"Route53VpcIds"}}.get(st, set())
    dead = {"CloudTrail": {"NotificationPath"}}.get(st, set())
    return (common | extra) - dead


PARAM_COUNTS = {"CloudTrail": 44, "VPCFlowLogs": 40, "WAF": 36, "Route53Resolver": 36,
                "CloudFront": 35, "LoadBalancer": 35, "S3AccessLogs": 35, "GenericS3": 35}


@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_parameter_counts(source, specialized, st):
    names = set(specialized[st]["Parameters"])
    assert names == _expected_params(source, st), sorted(names ^ _expected_params(source, st))
    assert len(names) == PARAM_COUNTS[st]
    # declarations are the source's, untouched
    for n in names:
        assert specialized[st]["Parameters"][n] == source["Parameters"][n], n


@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_specializing_is_deterministic(source, st):
    a = cs.dump(cs.specialize(source, {"SourceType": st}))
    b = cs.dump(cs.specialize(cs.load(source_path().read_text(encoding="utf-8")), {"SourceType": st}))
    assert a == b
    assert cs.dump(cs.specialize(cs.load(a), {})) == a


@pytest.mark.tools
@pytest.mark.parametrize("st", SOURCE_TYPES)
def test_specialized_validates(specialized, st, tmp_path):
    need("cfn-lint", "cfn-guard")
    path = tmp_path / f"{st}.yaml"
    path.write_text(cs.dump(specialized[st]), encoding="utf-8")
    r = subprocess.run(["cfn-lint", str(path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    g = subprocess.run(["cfn-guard", "validate", "--rules", str(lint.GUARD_RULES), "--data", str(path),
                        "--show-summary", "fail"], capture_output=True, text=True)
    assert g.returncode == 0, g.stdout + g.stderr
