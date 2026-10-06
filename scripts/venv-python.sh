#!/usr/bin/env bash
# Run Python from the repo's .venv, creating it and installing requirements.txt when it is missing or
# older than requirements.txt. The tools need python-hcl2, which a system python3 does not have.
#
#   bash scripts/venv-python.sh -m tools.templates catalog
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
stamp=.venv/.requirements-installed
if [ ! -x .venv/bin/python ] || [ ! -f "$stamp" ] || [ requirements.txt -nt "$stamp" ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
  touch "$stamp"
fi
exec .venv/bin/python "$@"
