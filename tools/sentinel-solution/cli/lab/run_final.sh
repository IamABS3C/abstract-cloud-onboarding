#!/usr/bin/env bash
# Final lab round: the guide's scripted card through the retired menu name (installs abstract-sentinel into a scratch
# home and hands the old options over), then compare, a piece install and removal named in install order, and removal of
# the resource group. Engine: Azure CLI. Evidence 345-349.
#   bash run_final.sh <scratch dir>
# shellcheck disable=SC2012  # run records are named by this tool
set -uo pipefail
# The lab's read-only group: the tool refuses to change it (the name stays out of the shipped module).
export ABSTRACT_SENTINEL_PROTECTED_GROUPS="${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}"
W="$1"; HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"; EV="$REPO/tools/sentinel-solution/lab/evidence"
RG="abs-cli5-final-$(date -u +%m%d%H%M)"; WS="abs-cli5-final-ws"
export AZURE_CONFIG_DIR="$HOME/.azure" HOME="$W/home" NO_COLOR=1 ABSTRACT_SENTINEL_NO_TTY=1
export PATH="/usr/local/microsoft/powershell/7:$PATH"
mkdir -p "$HOME"
cd "$W" || exit 1
rec() { r="$(ls -t "$W"/abstract-sentinel-reports/abstract-sentinel-2*.json | head -1)"; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("# run record", sys.argv[1].rsplit("/",1)[-1]); print(json.dumps({k:d[k] for k in ("engine","command","exitCode","steps","created","removed")}, indent=1))' "$r"; }
run() { f="$EV/$1"; shift; { echo ""; echo "\$ $*"; "$@" < /dev/null; echo "# exit code $?"; rec; } >> "$f" 2>&1; }
T="$REPO/templates/azure/azure-destination-sentinel-solution/scripts/abstract-sentinel-menu.sh"
echo "# Final round, $(date -u +%FT%TZ), scratch resource group $RG, engine Azure CLI, templates from this checkout. The guide's scripted card, through the retired menu name:" > "$EV/345-cli-final-old-menu-deploy.txt"
run 345-cli-final-old-menu-deploy.txt bash "$T" --non-interactive --yes --action deploy --resource-group "$RG" --create-workspace --workspace "$WS" --location eastus --vendors okta --playbooks no
A="$HOME/.local/bin/abstract-sentinel"
O=(--resource-group "$RG" --workspace "$WS" --no-update-check --no-color)
echo "# $(date -u +%FT%TZ) $RG" > "$EV/346-cli-final-compare.txt"
run 346-cli-final-compare.txt "$A" discovery compare "${O[@]}" --base "$REPO/templates/azure"
echo "# $(date -u +%FT%TZ) $RG: install two pieces, then remove them named in install order (the tool removes the playbook before the connector it calls)" > "$EV/347-cli-final-piece-remove-order.txt"
run 347-cli-final-piece-remove-order.txt "$A" deploy --items playbook-connector,playbook-enrich --yes "${O[@]}"
run 347-cli-final-piece-remove-order.txt "$A" remove --items playbook-connector,playbook-enrich --yes "${O[@]}"
echo "# $(date -u +%FT%TZ) $RG" > "$EV/348-cli-final-remove.txt"
run 348-cli-final-remove.txt "$A" workspace remove --items resource-group --yes "${O[@]}"
{ echo "# $(date -u +%FT%TZ) read back"; echo "az group exists $RG -> $(az group exists -n "$RG")"; } > "$EV/349-cli-final-cleanup-verified.txt"
echo "done"
