"""Checks on the real AWS templates that no single-template gate can make: a nested stack's
parameters against the template it loads, and the helper's inline Lambda source."""
import py_compile
import re
from pathlib import Path

import pytest

from tools.templates import cfn_specialize, params

REPO = Path(__file__).resolve().parents[3]
AWS = REPO / "templates" / "aws"
MULTI = AWS / "aws-source-multiple-sources-one-bucket" / "template.yaml"
HELPER = AWS / "aws-foundation-log-delivery-helper" / "template.yaml"


def _stacks():
    doc = cfn_specialize.load(MULTI.read_text(encoding="utf-8"))
    return {k: r for k, r in doc["Resources"].items() if r["Type"] == "AWS::CloudFormation::Stack"}


def test_the_multi_template_nests_every_source_it_offers():
    assert len(_stacks()) == 10


@pytest.mark.parametrize("logical_id", sorted(_stacks()))
def test_each_nested_stack_passes_exactly_what_its_target_declares(logical_id):
    """(a) every key a nested stack passes is a parameter of the template it loads, and (b) every
    parameter of that template without a Default is passed. CloudFormation refuses (a) at create
    time ("Parameters: [X] do not exist in the template") and (b) as a missing value; cfn-lint
    cannot follow a TemplateURL, so nothing else checks either."""
    props = _stacks()[logical_id]["Properties"]
    url = props["TemplateURL"]
    sub = url.get("Fn::Sub") if isinstance(url, dict) else None
    m = re.fullmatch(r"\$\{TemplateBaseUrl\}/(aws-[a-z0-9-]+)\.yaml", sub or "")
    assert m, f"{logical_id}: TemplateURL {url!r} is not ${{TemplateBaseUrl}}/<template-id>.yaml"
    target = AWS / m.group(1) / "template.yaml"
    assert target.is_file(), f"{logical_id}: {m.group(1)} is not an AWS template with a template.yaml"
    declared = params.cfn_params(params._cfn_doc(target.read_text(encoding="utf-8")))
    passed = set(props.get("Parameters") or {})
    assert sorted(passed - set(declared)) == [], f"{logical_id} passes keys {m.group(1)} does not declare"
    assert sorted(n for n, p in declared.items() if p.required and n not in passed) == [], \
        f"{logical_id} omits required parameters of {m.group(1)}"


def test_the_helper_inline_lambda_compiles(tmp_path):
    """The helper's Lambda ships as inline ZipFile source; a syntax error there deploys and
    then fails every custom-resource call. The source is a plain literal (no Fn::Sub)."""
    doc = cfn_specialize.load(HELPER.read_text(encoding="utf-8"))
    code = doc["Resources"]["HelperFunction"]["Properties"]["Code"]["ZipFile"]
    assert isinstance(code, str) and "def handler(" in code
    src = tmp_path / "index.py"
    src.write_text(code)
    py_compile.compile(str(src), doraise=True)
