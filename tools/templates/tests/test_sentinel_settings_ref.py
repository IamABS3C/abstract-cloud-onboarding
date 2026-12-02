"""Every setting of every Sentinel template has a description, and the reference renders every one of them.

A template that gains a parameter without a description fails here, so the settings reference can never silently skip one."""
import json

from tools.sentinel_playbook.settings_ref import AZURE, SENTINEL_TEMPLATES, coverage, render_template, settings


def test_every_setting_is_described():
    gaps = {f: (d, n) for f, (d, n) in coverage().items() if d != n}
    assert not gaps, f"settings without a description (described, total): {gaps}"


def test_reference_renders_every_parameter():
    for f in SENTINEL_TEMPLATES:
        params = json.loads((AZURE / f / "azuredeploy.json").read_text(encoding="utf-8"))["parameters"]
        html = render_template(f)
        missing = [p for p in params if f'id="set-{p}"' not in html]
        assert not missing, f"{f}: not in the reference: {missing}"


def test_secrets_never_show_a_value():
    for f in SENTINEL_TEMPLATES:
        for s in settings(f):
            if s.secure:
                assert s.default == "", f"{f}.{s.name} is secure but shows a default"


def test_form_location_for_the_solution():
    rows = {s.name: s for s in settings("azure-destination-sentinel-solution")}
    assert rows["location"].form == ["Basics › Region"]
    assert rows["customTablePlan"].form == ["Data collection › Plan of AbstractEventLogs_CL"] and rows["customTablePlan"].advanced
    assert rows["abstractApiKey"].secure and rows["abstractApiKey"].form == ["Playbooks › Abstract API key"]
