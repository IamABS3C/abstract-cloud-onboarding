#!/usr/bin/env bash
# Round 6 real-key run of abstract-sentinel through one engine and one Abstract tenant, against a NEW scratch resource group.
#   bash tools/sentinel-solution/cli/lab/run_r6.sh <cli|az> <acme|qa1> <first evidence number> <phase>
# Phases, in order: build (settings, workspace, Key Vault, app, intake, rule), abstract (key into Key Vault, destination
# create and read back), playbooks (connector, the three playbooks, the opt-in automation grant, automation rules),
# tests (Enrich; Verdict on each insight; Tune at Source), poller (API connector and Diagnose), remove (everything this run
# made, the destination last read back as gone).
# The tenant's API key is read from the macOS keychain into the tool's environment for one command at a time; the tool reads
# it once, stores it in the scratch Key Vault, and drops it. It is never printed or written. No Abstract rule is deleted.
# shellcheck disable=SC1090,SC2012  # the state file is written by this script; run records are named by this tool
set -uo pipefail
export ABSTRACT_SENTINEL_PROTECTED_GROUPS="${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}"
ENGINE="$1"; TENANT="$2"; N="$3"; PHASE="${4:-all}"
case "$TENANT" in
  acme) VA=k5ZkaL1zrx; BASEURL=https://api.abstractsecurity.app; KEYACCT=profile:acme:api_key; INSIGHTS="7UC6Ef8Pc9 xbeBOuj6S5 T608WA59Nz" ;;
  qa1) VA=IXu3wzoGTW; BASEURL=https://api.qa1.abstractsecurity.dev; KEYACCT=profile:QA:api_key; INSIGHTS="${QA1_INSIGHTS:-}" ;;
  *) echo "tenant is acme or qa1"; exit 2 ;;
esac
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
EV="$REPO/tools/sentinel-solution/lab/evidence"
PWSH=/usr/local/microsoft/powershell/7/pwsh
STATE="$HERE/state-r6-$ENGINE-$TENANT.env"     # names only, no secret
[ -f "$STATE" ] && . "$STATE"
if [ -z "${RG:-}" ]; then
  STAMP="$(date -u +%m%d%H%M)"
  RG="abs-r6-$ENGINE-$TENANT-$STAMP"; WS="abs-r6-$ENGINE-$TENANT-ws"; KV="abs6$ENGINE$(openssl rand -hex 3)"
  RUNS="$HERE/runs/r6-$ENGINE-$TENANT"; SET="$RUNS/settings.json"
  printf 'RG=%s\nWS=%s\nKV=%s\nSET=%s\nRUNS=%s\n' "$RG" "$WS" "$KV" "$SET" "$RUNS" > "$STATE"
fi
mkdir -p "$RUNS"
[ "$RG" != "abstract-sentinel-solution-lab" ] || { echo "read-only group"; exit 1; }
as() {
  if [ "$ENGINE" = az ]; then "$PWSH" -NoProfile -File "$HERE/azps-login.ps1" >/dev/null 2>&1; fi
  "$PWSH" -NoProfile -File "$HERE/as.ps1" "$@" --engine "$ENGINE" --settings "$SET" --report-dir "$RUNS" --no-update-check --no-color --non-interactive
}
step() {  # step NUMBER NAME -- command...   (a command starting KEY: gets the tenant's API key for that one run)
  local num="$1" name="$2"; shift 3
  local f; f="$EV/$num-r6-$ENGINE-$TENANT-$name.txt"
  { echo "# abstract-sentinel round 6, engine $ENGINE, tenant $TENANT ($VA), $(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo "# resource group $RG (scratch), workspace $WS"; } >> "$f"
  for cmd in "$@"; do
    echo "" >> "$f"; echo "\$ abstract-sentinel $cmd" >> "$f"
    local before; before="$(ls "$RUNS"/abstract-sentinel-*.json 2>/dev/null | wc -l)"
    if [[ "$cmd" == KEY:* ]]; then
      cmd="${cmd#KEY:}"
      # shellcheck disable=SC2086
      ABSTRACT_API_KEY="$(security find-generic-password -s abstract-integrations-lab -a "$KEYACCT" -w)" as $cmd < /dev/null >> "$f" 2>&1; rc=$?
    else
      # shellcheck disable=SC2086
      as $cmd < /dev/null >> "$f" 2>&1; rc=$?
    fi
    echo "# exit code $rc" >> "$f"
    local rec; rec="$(ls -t "$RUNS"/abstract-sentinel-*.json 2>/dev/null | head -1)"
    if [ -n "$rec" ] && [ "$(ls "$RUNS"/abstract-sentinel-*.json | wc -l)" -gt "$before" ]; then
      echo "# run record $(basename "$rec"):" >> "$f"
      python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps({k:d.get(k) for k in ("engine","command","exitCode","steps","created","removed")}, indent=1))' "$rec" >> "$f"
    fi
  done
  echo "wrote $f"
}
n() { printf '%03d' $((N + $1)); }
case "$PHASE" in
build)
  step "$(n 0)" build -- \
    "settings new --resource-group $RG --workspace $WS --location eastus --key-vault $KV --vendors okta --vendor-account $VA --destination-name abstract-sentinel-r6-$ENGINE-$RG --app-name abs-r6-$ENGINE-$TENANT-app --inactive --grant-automation-role --yes"
  python3 - "$SET" "$BASEURL" <<'PY'
import json, sys
p, url = sys.argv[1], sys.argv[2]
d = json.load(open(p)); d["abstract"]["baseUrl"] = url; json.dump(d, open(p, "w"), indent=2)
PY
  step "$(n 0)" build -- \
    "workspace install --items resource-group,workspace,sentinel --yes" \
    "playbooks install --items keyvault --yes" \
    "identity install --items app --yes" \
    "intake install --items intake --yes" \
    "deploy --items parser,rule-finding --yes"
  ;;
abstract)
  step "$(n 1)" abstract -- \
    "KEY:abstract install --items abstract-key --yes" \
    "KEY:abstract status" \
    "KEY:abstract install --items destination --yes" \
    "KEY:abstract status"
  ;;
playbooks)
  step "$(n 2)" playbooks -- \
    "playbooks install --items playbook-connector,playbook-enrich,playbook-verdict,playbook-tune --yes" \
    "playbooks install --items automation-grant --yes" \
    "playbooks install --items automation-rules --yes" \
    "playbooks status"
  ;;
tests)
  step "$(n 3)" playbook-tests -- "playbooks test --playbook Abstract-Enrich-Incident --yes"
  for i in $INSIGHTS; do step "$(n 3)" playbook-tests -- "playbooks test --playbook Abstract-Verdict --insight $i --yes"; done
  first="${INSIGHTS%% *}"
  if [ -n "$first" ]; then step "$(n 3)" playbook-tests -- "playbooks test --playbook Abstract-Tune-At-Source --insight $first --src-ip 203.0.113.10 --yes"; fi
  ;;
retest)
  # After the test fixes of 2026-12-05: Verdict on the first insight again, and Tune at Source on a false positive.
  first="${INSIGHTS%% *}"
  [ -n "$first" ] && step "$(n 3)" playbook-tests -- \
    "playbooks test --playbook Abstract-Verdict --insight $first --yes" \
    "playbooks test --playbook Abstract-Tune-At-Source --insight $first --src-ip 203.0.113.10 --yes"
  ;;
poller)
  step "$(n 4)" poller-and-diagnose -- \
    "intake install --items api-connector --yes" \
    "intake status --items api-connector" \
    "diagnose"
  ;;
remove)
  step "$(n 5)" remove -- \
    "KEY:abstract remove --items destination --yes" \
    "KEY:abstract status" \
    "playbooks remove --items automation-rules,automation-grant --yes" \
    "playbooks remove --items playbook-tune,playbook-verdict,playbook-enrich,playbook-connector --yes" \
    "identity remove --items app --yes" \
    "workspace remove --items resource-group --yes"
  ;;
esac
