"""What the portal's Connect does with a codeless connector package (first real Connect, group abs-r8-connect-12072154,
2026-12-07). Connect does not use the rule a deployment made: it reads the rule in the stored contentTemplate and writes its
own, Microsoft-Sentinel-<that name>-<first 12 characters of the workspace's customer id>, with its own endpoint,
ASI-<customer id>. That adds 32 characters and Azure allows 64, so a name with the workspace in it was refused."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ADDED = len("Microsoft-Sentinel-") + len("-") + 12
BASE = "https://api.abstractsecurity.app"
FILES = [REPO / "tools/sentinel-ccf/pull/mainTemplate.json", REPO / "tools/sentinel-ccf/push/mainTemplate.json",
         REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json",
         REPO / "templates/azure/_pieces/azure-destination-sentinel-solution/api-connector/azuredeploy.json"]


def nodes(n):
    if isinstance(n, dict):
        yield n
        for v in n.values():
            yield from nodes(v)
    elif isinstance(n, list):
        for v in n:
            yield from nodes(v)


def longest(name: str) -> int:
    """The longest a rule name can be: literals as written, take(x, n) as n, any other value as a 63-character workspace."""
    if not name.startswith("["):
        return len(name)
    n = sum(int(m) for m in re.findall(r"take\([^,]*\([^)]*\),\s*(\d+)\)", name))
    rest = re.sub(r"take\([^,]*\([^)]*\),\s*\d+\)", "", name)
    n += 63 * len(re.findall(r"(?:parameters|variables)\('[^']*'\)", rest))
    return n + sum(len(x) for x in re.findall(r"'([^']*)'", re.sub(r"(?:parameters|variables)\('[^']*'\)", "", rest)))


def connect_rules(doc):
    return [r["name"] for t in nodes(doc) if str(t.get("type", "")).endswith("/contentTemplates")
            for r in nodes(t.get("properties", {}).get("mainTemplate", {})) if r.get("type") == "Microsoft.Insights/dataCollectionRules"]


def test_the_length_helper():
    assert ADDED == 32 and longest("Abstract-Api-DCR") == 16
    assert longest("[concat('Abstract-Api-DCR-', take(parameters('workspace'), 47))]") == 64
    assert longest("[concat('a-', parameters('workspace'))]") == 65


def test_no_other_package_has_a_rule_name_connect_cannot_use():
    """The whole repository, so a new codeless connector package is checked without being listed here."""
    bad, seen = [], 0
    for root in ("templates", "tools/sentinel-ccf", "tools/sentinel_playbook/files", "docs/public"):
        for p in (REPO / root).glob("**/*.json"):
            text = p.read_text(encoding="utf-8", errors="ignore")
            if "/contentTemplates" in text and "Microsoft.Insights/dataCollectionRules" in text:
                names = connect_rules(json.loads(text)); seen += bool(names)
                bad += [f"{p.relative_to(REPO)}: {n}" for n in names if longest(n) + ADDED > 64]
    assert seen >= len(FILES) and not bad, (seen, bad)


@pytest.mark.parametrize("path", FILES, ids=lambda p: "/".join(p.parts[-2:]))
def test_connects_rule_name_fits(path):
    names = connect_rules(json.loads(path.read_text()))
    assert names, "no connector rule found"
    for n in names:
        assert longest(n) + ADDED <= 64, f"{n}: Connect would write up to {longest(n) + ADDED} characters"


@pytest.mark.parametrize("path", [p for p in FILES if "push" not in p.parts], ids=lambda p: "/".join(p.parts[-2:]))
def test_the_base_url_may_be_left_blank(path):
    doc = json.loads(path.read_text())
    boxes = [n["parameters"] for n in nodes(doc) if n.get("type") == "Textbox" and n["parameters"].get("name") == "baseUrl"]
    assert boxes
    for b in boxes:
        assert b["validations"] == {"required": False} and BASE in b["label"] and "optional" in b["label"]
    params = [n["baseUrl"] for n in nodes(doc) if isinstance(n.get("baseUrl"), dict) and "apiKey" in n]
    assert params and all(p == {"defaultValue": "", "type": "string"} for p in params)
    ends = [n["request"]["apiEndpoint"] for n in nodes(doc) if isinstance(n.get("request"), dict) and "apiEndpoint" in n["request"]]
    assert len(ends) >= 4
    for e in ends:
        assert e.startswith(f"[[concat(if(empty(parameters('baseUrl')), '{BASE}', parameters('baseUrl')), '/v"), e
