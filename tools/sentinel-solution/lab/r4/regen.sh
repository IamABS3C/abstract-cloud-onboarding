#!/usr/bin/env bash
# Round 4: rebuild every generated Sentinel output in dependency order: the round 3 chain (workbook, pack, content,
# templates, forms, guides), then the pieces, the menu installers, the guide again (it reads the piece catalog) and the PDF.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
PY=.venv/bin/python
bash tools/sentinel-solution/lab/r3/regen.sh
$PY tools/sentinel-solution/pieces/build_pieces.py >/dev/null
$PY tools/sentinel-solution/menu/build_menus.py >/dev/null
$PY -m tools.sentinel_discovery_page.page >/dev/null
$PY -m tools.sentinel_walkthrough.model >/dev/null
$PY -m tools.sentinel_walkthrough.page >/dev/null
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib ~/.claude/.venvs/abstract-doc/bin/python -m tools.sentinel_walkthrough.pdf_edition >/dev/null
echo regenerated round 4
