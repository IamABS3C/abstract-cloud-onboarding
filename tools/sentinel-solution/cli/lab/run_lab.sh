#!/usr/bin/env bash
# Lab run of abstract-sentinel through one engine against a NEW scratch resource group (subscription of the lab only).
#   bash tools/sentinel-solution/cli/lab/run_lab.sh <cli|az> <first evidence number> <phase>
# Phases run in order: build (resource group to playbooks), abstract (ACME destination and key), discovery, menu, remove.
# Every command's output goes to an evidence file; the ACME API key is read from the macOS keychain into the tool's
# environment for one command at a time and never printed or written (the tool reads it once and drops it).
# shellcheck disable=SC1090,SC2012  # the state file is written by this script; run records are named by this tool
set -uo pipefail
# The lab's read-only group: the tool refuses to change it (the name stays out of the shipped module).
export ABSTRACT_SENTINEL_PROTECTED_GROUPS="${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}"
ENGINE="$1"; N="$2"; PHASE="${3:-all}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
EV="$REPO/tools/sentinel-solution/lab/evidence"
PWSH=/usr/local/microsoft/powershell/7/pwsh
STATE="$HERE/state-$ENGINE.env"         # gitignored by name below; holds names only, no secret
[ -f "$STATE" ] && . "$STATE"
if [ -z "${RG:-}" ]; then
  STAMP="$(date -u +%m%d%H%M)"
  RG="abs-cli5-$ENGINE-$STAMP"; WS="abs-cli5-$ENGINE-ws"; KV="abs5$ENGINE$(openssl rand -hex 3)"
  SET="$HERE/runs/$ENGINE/settings.json"; RUNS="$HERE/runs/$ENGINE"
  printf 'RG=%s\nWS=%s\nKV=%s\nSET=%s\nRUNS=%s\n' "$RG" "$WS" "$KV" "$SET" "$RUNS" > "$STATE"
fi
mkdir -p "$RUNS"
[ "$RG" != "abstract-sentinel-solution-lab" ] || { echo "read-only group"; exit 1; }
as() {
  if [ "$ENGINE" = az ]; then "$PWSH" -NoProfile -File "$HERE/azps-login.ps1" >/dev/null 2>&1; fi
  "$PWSH" -NoProfile -File "$HERE/as.ps1" "$@" --engine "$ENGINE" --settings "$SET" --report-dir "$RUNS" --no-update-check --no-color
}
step() {  # step NUMBER NAME -- command...
  local num="$1" name="$2"; shift 3
  local f; f="$EV/$num-cli-$ENGINE-$name.txt"
  { echo "# abstract-sentinel lab, engine $ENGINE, $(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo "# resource group $RG (scratch), workspace $WS"; } >> "$f"
  for cmd in "$@"; do
    echo "" >> "$f"; echo "\$ abstract-sentinel $cmd" >> "$f"
    local before; before="$(ls "$RUNS"/abstract-sentinel-*.json 2>/dev/null | wc -l)"
    # shellcheck disable=SC2086
    if [[ "$cmd" == ACME:* ]]; then
      cmd="${cmd#ACME:}"
      ABSTRACT_API_KEY="$(security find-generic-password -a "profile:acme:api_key" -w)" as $cmd >> "$f" 2>&1; rc=$?
    else
      as $cmd < /dev/null >> "$f" 2>&1; rc=$?
    fi
    echo "# exit code $rc" >> "$f"
    local rec; rec="$(ls -t "$RUNS"/abstract-sentinel-*.json 2>/dev/null | head -1)"
    if [ -n "$rec" ] && [ "$(ls "$RUNS"/abstract-sentinel-*.json | wc -l)" -gt "$before" ]; then
      echo "# run record $(basename "$rec"):" >> "$f"
      python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps({k:d[k] for k in ("engine","command","exitCode","steps","created","removed")}, indent=1))' "$rec" >> "$f"
    fi
  done
  echo "wrote $f"
}
n() { printf '%03d' $((N + $1)); }
case "$PHASE" in
build)
  step "$(n 0)" setup-and-settings -- \
    "setup status" \
    "setup install --items log-analytics,Microsoft.PowerShell.SecretManagement --yes" \
    "settings new --resource-group $RG --workspace $WS --location eastus --key-vault $KV --vendors okta --vendor-account k5ZkaL1zrx --destination-name abstract-sentinel-lab-$ENGINE-$RG --app-name abs-cli5-$ENGINE-app --inactive --yes" \
    "settings export-arm --out $RUNS/arm.parameters.json" \
    "settings import-arm --file $RUNS/arm.parameters.json --out $RUNS/imported.settings.json" \
    "settings show"
  step "$(n 1)" workspace -- \
    "workspace status" \
    "workspace install --items resource-group,workspace,sentinel --what-if" \
    "workspace install --items resource-group,workspace,sentinel --yes" \
    "workspace status"
  step "$(n 2)" identity-and-keyvault -- \
    "playbooks install --items keyvault --yes" \
    "identity install --items app,managed-identity --yes" \
    "identity status"
  step "$(n 3)" intake -- \
    "intake install --items intake --what-if" \
    "intake install --items intake --yes" \
    "intake install --items data-connector --yes" \
    "intake status --items intake,data-connector,vendor-okta"
  step "$(n 4)" content -- \
    "deploy --items parser,workbook,rules,hunt-rare-product --what-if" \
    "deploy --items parser,workbook,rules,hunt-rare-product --yes" \
    "content status --items parser,workbook,rules,hunt-rare-product" \
    "content update --items rule-finding --yes"
  ;;
content)
  step "$(n 8)" content-rerun -- \
    "deploy --items workbook,rules,hunt-rare-product --yes" \
    "content status --items parser,workbook,rules,hunt-rare-product" \
    "content update --items rule-finding --yes"
  ;;
abstract)
  step "$(n 5)" abstract-acme -- \
    "ACME:abstract install --items abstract-key --yes" \
    "ACME:abstract install --items abstract-key-new --key-days 1 --yes" \
    "ACME:abstract install --items destination --yes" \
    "ACME:abstract status" \
    "abstract fields"
  step "$(n 6)" playbooks -- \
    "playbooks install --items playbook-connector,playbook-enrich --yes" \
    "playbooks install --items automation-rules --yes" \
    "playbooks status" \
    "playbooks test --playbook Abstract-Enrich-Incident --yes"
  ;;
discovery)
  step "$(n 7)" discovery-and-diagnose -- \
    "discovery assessment" \
    "discovery inventory" \
    "discovery export" \
    "discovery install --items inventory-workbook --yes" \
    "discovery status" \
    "diagnose" \
    "reports" \
    "update --check"
  ;;
remove)
  step "$(n 9)" remove -- \
    "ACME:abstract remove --items destination --yes" \
    "ACME:abstract remove --items abstract-key-new --yes" \
    "ACME:abstract status" \
    "discovery remove --items inventory-workbook --yes" \
    "playbooks remove --items playbook-enrich,playbook-connector --yes" \
    "content remove --items hunt-rare-product,rules,workbook,parser --yes" \
    "intake remove --items data-connector,intake --yes" \
    "identity remove --items app,managed-identity --yes" \
    "playbooks remove --items keyvault --yes" \
    "workspace remove --items workspace --yes" \
    "workspace remove --items resource-group --yes"
  ;;
esac
