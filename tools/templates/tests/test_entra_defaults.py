"""azure-source-entra-id-logs-tenant: one default category list, with MicrosoftGraphActivityLogs off.

The category list lives in three places: main.bicep, template.yml (which the README and app are generated from) and
the portal form's defaultValue. validate compares parameter names and types, not defaults, and not the form's
defaults at all, so a form could keep turning on a category the template turned off. MicrosoftGraphActivityLogs is
off by default because it grows steeply with user count and can dominate a namespace; enableGraphActivityLogs
(default false) turns it on.
"""
import json
import re
from pathlib import Path

import yaml

FOLDER = Path(__file__).resolve().parents[3] / "templates" / "azure" / "azure-source-entra-id-logs-tenant"
GRAPH = "MicrosoftGraphActivityLogs"


def _bicep() -> str:
    return (FOLDER / "main.bicep").read_text(encoding="utf-8")


def _bicep_default() -> list[str]:
    m = re.search(r"param entraLogCategories array = \[([^\]]*)\]", _bicep())
    return re.findall(r"'([^']+)'", m.group(1))


def _yml() -> dict:
    return {p["name"]: p for p in yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))["parameters"]}


def _form_default() -> list[str]:
    form = json.loads((FOLDER / "uiFormDefinition.json").read_text(encoding="utf-8"))

    def walk(els):
        for e in els:
            yield e
            yield from walk(e.get("elements", []))
    field = next(e for s in form["view"]["properties"]["steps"] for e in walk(s["elements"])
                 if e.get("name") == "entraLogCategories")
    return field["defaultValue"]


def test_the_three_defaults_agree():
    assert _bicep_default() == _yml()["entraLogCategories"]["default"] == _form_default()


def test_graph_activity_is_off_by_default_and_still_a_parameter():
    assert GRAPH not in _bicep_default()
    assert GRAPH not in _form_default()
    assert re.search(r"param enableGraphActivityLogs bool = false", _bicep())
    assert _yml()["enableGraphActivityLogs"]["default"] is False
    # the switch reaches the setting: the logs loop and the output use the list it extends
    assert "union(entraLogCategories, enableGraphActivityLogs ? [ 'MicrosoftGraphActivityLogs' ] : [])" in _bicep()
    assert "logs: [for category in streamedCategoryList:" in _bicep()
    assert "output streamedCategories array = streamedCategoryList" in _bicep()


def test_the_form_still_offers_graph_activity():
    form = (FOLDER / "uiFormDefinition.json").read_text(encoding="utf-8")
    assert f'"value": "{GRAPH}"' in form
