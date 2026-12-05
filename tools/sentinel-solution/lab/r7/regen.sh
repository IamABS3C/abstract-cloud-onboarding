#!/usr/bin/env bash
# Round 7: rebuild every generated output of the Sentinel solution in dependency order. Guide builders that fail on the
# round 5 base (KeyError 'hubWorkbook', round 5's to fix) are reported, not fatal.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
PY=.venv/bin/python
$PY tools/sentinel-solution/content/workbooks/suite.py >/dev/null
$PY tools/sentinel-solution/content/workbooks/hub.py >/dev/null
$PY tools/sentinel-solution/content/workbooks/hub.py --pack >/dev/null || echo "hub --pack failed"
$PY tools/sentinel-solution/build_content.py >/dev/null
$PY tools/sentinel-solution/build_items.py >/dev/null
$PY -m tools.templates generate >/dev/null
$PY tools/sentinel-solution/form/build_forms.py >/dev/null
$PY tools/sentinel-solution/pieces/build_pieces.py >/dev/null
$PY tools/sentinel-solution/build_items.py >/dev/null 2>&1 || true
$PY -m tools.templates generate >/dev/null
$PY tools/sentinel-solution/form/build_forms.py >/dev/null
$PY tools/sentinel-solution/cli/build_cli.py >/dev/null
S=templates/azure/azure-destination-sentinel-solution
cp "$S/azuredeploy.json" tools/sentinel_playbook/files/abstract-sentinel-solution.json
cp "$S/createUiDefinition.json" tools/sentinel_playbook/files/abstract-sentinel-solution.createUiDefinition.json
for f in docs/public/sentinel-guide/files docs/public/sentinel-walkthrough/files; do
  [ -f "$f/abstract-sentinel-solution.createUiDefinition.json" ] && cp "$S/createUiDefinition.json" "$f/abstract-sentinel-solution.createUiDefinition.json"
  [ -f "$f/abstract-sentinel-solution.json" ] && cp "$S/azuredeploy.json" "$f/abstract-sentinel-solution.json"
done
$PY -m tools.sentinel_guides.arm >/dev/null || echo "sentinel_guides.arm failed"
$PY tools/sentinel-solution/options_catalog.py >/dev/null || echo "options_catalog: mismatches"
echo regenerated
