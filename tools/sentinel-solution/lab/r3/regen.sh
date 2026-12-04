#!/usr/bin/env bash
# Round 3: rebuild every generated Sentinel output in dependency order (workbook, pack, content, templates, forms, guides).
set -euo pipefail
cd "$(dirname "$0")/../../../.."
PY=.venv/bin/python
$PY tools/sentinel-solution/content/workbooks/hub.py >/dev/null
$PY tools/sentinel-solution/content/workbooks/hub.py --pack >/dev/null
$PY tools/sentinel-solution/build_content.py >/dev/null
bash scripts/venv-python.sh -m tools.templates generate >/dev/null
$PY tools/sentinel-solution/form/build_forms.py >/dev/null
S=templates/azure/azure-destination-sentinel-solution
cp "$S/azuredeploy.json" tools/sentinel_playbook/files/abstract-sentinel-solution.json
cp "$S/createUiDefinition.json" tools/sentinel_playbook/files/abstract-sentinel-solution.createUiDefinition.json
cp "$S/scripts/Install-AbstractSentinel.ps1" tools/sentinel_playbook/files/Install-AbstractSentinel.ps1
$PY -m tools.sentinel_guides.manual --out docs/public/sentinel-manual >/dev/null
$PY -m tools.sentinel_guides.arm >/dev/null
$PY -m tools.sentinel_playbook.build --out docs/public/sentinel-guide >/dev/null
$PY -m tools.sentinel_walkthrough.model >/dev/null
$PY -m tools.sentinel_walkthrough.page >/dev/null
echo regenerated
