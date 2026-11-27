"""azure-monitoring-event-hub-health-alerts: every ingestion-stopped window is one Azure accepts for a metric alert.

The template once built the window as PT<minutes>M, so its own default of 60 compiled to PT60M, which Azure refuses
at preflight ("Invalid time span. It must be one of [PT1M, PT5M, PT10M, PT15M, PT30M, PT1H, PT6H, PT12H, P1D]",
lab run 2026-11-27, lab-evidence/guide-snippets/00-health-alerts.txt). The parameter now takes only those windows
(from 5 minutes up) and maps each to its duration; the portal form offers the same list.
"""
import json
from pathlib import Path

import yaml

FOLDER = Path(__file__).resolve().parents[3] / "templates" / "azure" / "azure-monitoring-event-hub-health-alerts"
AZURE_WINDOWS = {"PT1M", "PT5M", "PT10M", "PT15M", "PT30M", "PT1H", "PT6H", "PT12H", "P1D"}


def test_every_allowed_window_maps_to_a_window_azure_accepts():
    arm = json.loads((FOLDER / "azuredeploy.json").read_text(encoding="utf-8"))
    allowed = arm["parameters"]["ingestionStoppedWindowMinutes"]["allowedValues"]
    assert allowed == [5, 10, 15, 30, 60, 360, 720, 1440]
    text = (FOLDER / "main.bicep").read_text(encoding="utf-8")
    for minutes in allowed:
        line = next(l for l in text.splitlines() if l.strip().startswith(f"'{minutes}':"))
        assert line.split(":", 1)[1].strip().strip("'") in AZURE_WINDOWS, minutes
    assert "windowSize: 'PT${ingestionStoppedWindowMinutes}M'" not in text


def test_template_yml_and_form_offer_the_same_windows():
    t = yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))
    p = next(p for p in t["parameters"] if p["name"] == "ingestionStoppedWindowMinutes")
    assert p["allowed"] == [5, 10, 15, 30, 60, 360, 720, 1440] and p["default"] == 60
    form = (FOLDER / "createUiDefinition.json").read_text(encoding="utf-8")
    doc = json.loads(form)

    def walk(x):
        if isinstance(x, dict):
            if x.get("name") == "ingestionStoppedWindowMinutes":
                yield x
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    field = next(walk(doc))
    assert [v["value"] for v in field["constraints"]["allowedValues"]] == p["allowed"]
