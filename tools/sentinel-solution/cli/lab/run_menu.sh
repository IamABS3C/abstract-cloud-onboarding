#!/usr/bin/env bash
# The menu, driven through standard input (plain menu: no terminal), once per engine, against the lab run's settings:
# 1 Setup check, 4 Workspace status, 3 Identity status, 2 Settings show, D Diagnose, R Reports, Q Quit.
#   bash tools/sentinel-solution/cli/lab/run_menu.sh <cli|az> <evidence number>
# shellcheck disable=SC1090,SC2059  # the state file is written by run_lab.sh; KEYS is a fixed format
set -uo pipefail
# The lab's read-only group: the tool refuses to change it (the name stays out of the shipped module).
export ABSTRACT_SENTINEL_PROTECTED_GROUPS="${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}"
ENGINE="$1"; NUM="$2"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
. "$HERE/state-$ENGINE.env"
PWSH=/usr/local/microsoft/powershell/7/pwsh
F="$REPO/tools/sentinel-solution/lab/evidence/$NUM-cli-$ENGINE-menu.txt"
[ "$ENGINE" = az ] && "$PWSH" -NoProfile -File "$HERE/azps-login.ps1" >/dev/null 2>&1
KEYS='1\n1\n4\n4\n5\n3\n3\n4\n2\n6\nD\nR\nQ\n'
{ echo "# abstract-sentinel menu, engine $ENGINE, $(date -u +%Y-%m-%dT%H:%M:%SZ), keys typed: $(printf '%s' "$KEYS" | tr '\n' ' ' | sed 's/\\n/ /g')"
  printf "$KEYS" | "$PWSH" -NoProfile -File "$HERE/as.ps1" --engine "$ENGINE" --settings "$SET" --report-dir "$RUNS" --no-update-check --no-color
  echo "# exit code $?"; } > "$F" 2>&1
echo "wrote $F"
