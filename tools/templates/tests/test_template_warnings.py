"""Customer-facing warnings the old catalog carried must survive the port.

A diagnostic setting is written whole: redeploying one with the same name replaces its category list
rather than merging it, so categories someone added by hand are lost. The old Entra deploy_command
said so; the port kept only the read-back command, as a verify step."""
from pathlib import Path

import yaml

AZURE = Path(__file__).resolve().parents[3] / "templates" / "azure"


def _prereqs(tid: str) -> str:
    raw = yaml.safe_load((AZURE / tid / "template.yml").read_text(encoding="utf-8"))
    return "\n".join(raw.get("prerequisites", []))


def test_diagnostic_setting_templates_warn_that_a_redeploy_replaces_categories():
    for tid, readback in [("azure-source-entra-id-logs-tenant", "microsoft.aadiam/diagnosticSettings"),
                          ("azure-source-activity-log-subscription", "az monitor diagnostic-settings subscription list")]:
        text = _prereqs(tid)
        assert "replaces the named diagnostic setting's category list rather than merging it" in text, tid
        assert readback in text, tid
        assert "replaces the named diagnostic setting" in (AZURE / tid / "README.md").read_text(encoding="utf-8"), tid
