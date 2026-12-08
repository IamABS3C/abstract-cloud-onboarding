#!/usr/bin/env bash
# One evidence file of chosen abstract-sentinel commands, for one engine, against that engine's lab settings.
#   bash run_steps.sh <cli|az> <evidence file name> "command" ["ACME:command" ...]
# A command prefixed ACME: gets the ACME API key from the macOS keychain in its environment (never printed or written).
# ABSTRACT_SENTINEL_BASE, when set, is the folder of templates the tool reads (a frozen copy of templates/azure).
# shellcheck disable=SC1090,SC2086,SC2012  # the state file is written by run_lab.sh; commands are split on purpose
set -uo pipefail
# The lab's read-only group: the tool refuses to change it (the name stays out of the shipped module).
export ABSTRACT_SENTINEL_PROTECTED_GROUPS="${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}"
ENGINE="$1"; NAME="$2"; shift 2
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
. "$HERE/state-$ENGINE.env"
PWSH=/usr/local/microsoft/powershell/7/pwsh
F="$REPO/tools/sentinel-solution/lab/evidence/$NAME"
{ echo "# abstract-sentinel lab, engine $ENGINE, $(date -u +%Y-%m-%dT%H:%M:%SZ), resource group $RG (scratch), templates from ${ABSTRACT_SENTINEL_BASE:-this checkout}"; } >> "$F"
for cmd in "$@"; do
  [ "$ENGINE" = az ] && "$PWSH" -NoProfile -File "$HERE/azps-login.ps1" >/dev/null 2>&1
  echo "" >> "$F"; echo "\$ abstract-sentinel ${cmd#ACME:}" >> "$F"
  args=(--engine "$ENGINE" --settings "$SET" --report-dir "$RUNS" --no-update-check --no-color)
  if [[ "$cmd" == ACME:* ]]; then
    ABSTRACT_API_KEY="$(security find-generic-password -a "profile:acme:api_key" -w)" "$PWSH" -NoProfile -File "$HERE/as.ps1" ${cmd#ACME:} "${args[@]}" >> "$F" 2>&1 < /dev/null
  else
    "$PWSH" -NoProfile -File "$HERE/as.ps1" $cmd "${args[@]}" >> "$F" 2>&1 < /dev/null
  fi
  echo "# exit code $?" >> "$F"
  rec="$(ls -t "$RUNS"/abstract-sentinel-*.json | head -1)"
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("# run record", sys.argv[1].rsplit("/",1)[-1]); print(json.dumps({k:d[k] for k in ("engine","command","exitCode","steps","created","removed")}, indent=1))' "$rec" >> "$F"
done
echo "wrote $F"
