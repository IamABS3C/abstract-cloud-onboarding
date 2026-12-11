#!/usr/bin/env bash
# abstract-sentinel 1.2.2: one Abstract destination per Data Collection Rule, proved against QA1 only (never another
# tenant), with the installer served from the publish_destinations build into a temporary HOME (r12_served.sh).
#   r12_dest.sh azure   <port> <home>   new group abs-r12-dest-<ts>, workspace, Key Vault, app and the intake with two family
#                                       rules (saas: okta; cloud: aws-cloudtrail), all through the installed tool
#   r12_dest.sh abstract <port> <home> <step>   install | status | remove: the destinations on QA1, inactive, abs-r12-dest*
#   r12_dest.sh cleanup <port> <home>   delete the group, the app and the purged Key Vault, one call each, and read them back
# The QA1 key is read from the keychain into ABSTRACT_API_KEY for the one command that needs it, never printed or written.
# Every Azure object and every QA1 configuration is logged in tools/sentinel-solution/lab/r7/created-objects.md.
# shellcheck disable=SC1090
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"; LOG="$REPO/tools/sentinel-solution/lab/r7/created-objects.md"
RUN="$HERE/runs/r12-dest"; STATE="$RUN/state.env"; mkdir -p "$RUN"
log() { echo "| $(date '+%Y-%m-%d %H:%M') | $1 | $2 | $3 |" >> "$LOG"; }
SUB=507fb9e4-adf6-4813-aee4-793198e23390
[ "$(az account show --query id -o tsv)" = "$SUB" ] || { echo "not the lab subscription"; exit 1; }
cmd="$1"; PORT="$2"; H="$3"; shift 3
[ -f "$STATE" ] && . "$STATE"
AS() { "$HERE/r12_served.sh" run "$PORT" "$H" "$@" --settings "$SET" --no-update-check --no-color --non-interactive; }
qa1() { ABSTRACT_API_KEY="$(security find-generic-password -s abstract-integrations-lab -a profile:QA:api_key -w | tr -d '\n')" AS "$@"; }

case "$cmd" in
  azure)
    if [ -z "${RG:-}" ]; then
      TS=$(date -u +%m%d%H%M); RG="abs-r12-dest-$TS"; WS="abs-r12-dest-ws"; KV="absr12d$(openssl rand -hex 3)"; APP="abs-r12-dest-app-$TS"; SET="$RUN/settings.json"
      printf 'RG=%s\nWS=%s\nKV=%s\nAPP=%s\nSET=%s\n' "$RG" "$WS" "$KV" "$APP" "$SET" > "$STATE"
    fi
    AS settings new --resource-group "$RG" --workspace "$WS" --location eastus --key-vault "$KV" --vendors okta,aws-cloudtrail \
      --families saas,cloud --vendor-account IXu3wzoGTW --destination-name abs-r12-dest --app-name "$APP" --inactive --out "$SET" || exit 1
    # QA1, and every destination made inactive (new ones only; a same-named one keeps its state, and there is none).
    python3 - "$SET" <<'PY'
import json, sys
p = sys.argv[1]; s = json.load(open(p))
s["abstract"]["baseUrl"] = "https://api.qa1.abstractsecurity.dev"; s["abstract"]["active"] = False
json.dump(s, open(p, "w"), indent=2)
PY
    AS workspace install --items resource-group,workspace,sentinel --yes || exit 1
    log "lab subscription" "scratch group $RG (eastus), workspace $WS and Microsoft Sentinel on it, by abstract-sentinel 1.2.2 (served build) for the per-family destination proof" created
    AS playbooks install --items keyvault --yes || exit 1
    log "lab subscription" "Key Vault $KV in $RG" created
    AS identity install --items app --yes || exit 1
    log "Entra (lab tenant)" "app registration $APP, its service principal and a client secret kept in $KV" created
    AS intake install --items intake,family-saas,family-cloud --yes || exit 1
    log "lab subscription" "data collection endpoint abstract-dce, rules abstract-dcr, abstract-dcr-saas, abstract-dcr-cloud and their tables in $RG" created
    ;;
  abstract)
    case "$1" in
      install) qa1 abstract install --items abstract-key,destination --yes ;;
      destination) qa1 abstract install --items destination --yes ;;
      status) qa1 abstract status ;;
      remove) qa1 abstract remove --items destination --yes ;;
    esac ;;
  cleanup)
    AID=$(az ad app list --display-name "$APP" --query "[0].appId" -o tsv)
    if [ -n "$AID" ]; then az ad app delete --id "$AID" && log "Entra (lab tenant)" "app registration $APP ($AID) and its service principal" deleted; fi
    az group delete -n "$RG" --yes && log "lab subscription" "group $RG with everything in it" deleted
    az keyvault purge -n "$KV" -l eastus && log "lab subscription" "soft-deleted Key Vault $KV (held the QA1 key as a secret)" purged
    echo "read back:"; az group exists -n "$RG"; az ad app list --display-name "$APP" --query "length(@)" -o tsv
    az keyvault list-deleted --query "[?name=='$KV'] | length(@)" -o tsv
    ;;
esac
