#!/usr/bin/env bash
# Round 9 proof: the full solution template without the API connector's top-level rule and endpoint, in the lab
# subscription. No Abstract key, no Abstract account id, createAbstractDestination false: nothing here reaches an
# Abstract tenant. Reuses r7_deploy.sh (grant, deploy) and r7_verify.py (readback) with their own run folders.
#   r9_trim.sh fresh   <rebuilt template>                     new group abs-r9-trim-<ts>, one deployment, read back
#   r9_trim.sh upgrade <published template> <rebuilt template> new group abs-r9-upg-<ts>, published first, rebuilt over it
#   r9_trim.sh apiread <run>                                  the rules and endpoints in the run's group, and the two ids round 7 made
#   r9_trim.sh cleanup <run>                                  delete the run's group and app, one call each, and read them back
# Every Azure object created or deleted is logged in tools/sentinel-solution/lab/r7/created-objects.md.
# shellcheck disable=SC1090,SC1091  # the state file is written by this script
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"; LOG="$REPO/tools/sentinel-solution/lab/r7/created-objects.md"
log() { echo "| $(date '+%Y-%m-%d %H:%M') | lab subscription | $1 | $2 |" >> "$LOG"; }
SUB=507fb9e4-adf6-4813-aee4-793198e23390
[ "$(az account show --query id -o tsv)" = "$SUB" ] || { echo "not the lab subscription"; exit 1; }

prep() {   # $1 run folder name, $2 group prefix
  local run="$1" D="$HERE/runs/$1" TS; TS=$(date -u +%m%d%H%M)
  [ ! -e "$D" ] || { echo "$D exists"; exit 1; }
  mkdir -p "$D"
  RG="$2-$TS"; WS="$2-ws-$TS"; APP="$2-app-$TS"
  az group create -n "$RG" -l eastus --tags purpose=r9-api-connector-trim --query properties.provisioningState -o tsv || exit 1
  log "scratch group $RG (eastus) for the round 9 API connector trim proof ($run); the template creates workspace $WS in it" created
  AID=$(az ad app create --display-name "$APP" --sign-in-audience AzureADMyOrg --query appId -o tsv) || exit 1
  OID=$(az ad sp create --id "$AID" --query id -o tsv) || exit 1
  log "Entra (lab tenant): app registration $APP ($AID) and its service principal, no secret, the template's principalId for $run" created
  printf 'RG=%s\nWS=%s\nAPP=%s\nAID=%s\nOID=%s\n' "$RG" "$WS" "$APP" "$AID" "$OID" > "$D/state.env"
}

deploy() {   # $1 run, $2 template, $3 deployment number
  local D="$HERE/runs/$1"
  cp "$2" "$D/azuredeploy.json"; shasum -a 256 "$D/azuredeploy.json"
  if [ "$3" = 1 ]; then R7_RUN="$1" R7_HUB=1 R7_GRANT=template bash "$HERE/r7_deploy.sh" grant || return 1; sleep 60
  else
    . "$D/state.env"
    az deployment group what-if -g "$RG" -n "r7-full-$3" --template-file "$D/azuredeploy.json" --parameters @"$D/parameters.json" --no-pretty-print -o json > "$D/whatif-$3.json" 2> "$D/whatif-$3.err"
    echo "what-if $3 exit $?"
    python3 -c "
import json,collections;d=json.load(open('$D/whatif-$3.json'));print(collections.Counter(c['changeType'] for c in d['changes']))
for c in d['changes']:
    if c['changeType'] in ('Delete','Create') or 'dataCollection' in c['resourceId']: print(' ', c['changeType'], c['resourceId'].split('/providers/',1)[1])"
  fi
  R7_RUN="$1" bash "$HERE/r7_deploy.sh" deploy "$3"
}

apiread() {   # what rules and endpoints the group holds; GET the two ids round 7 made
  . "$HERE/runs/$1/state.env"
  local P="/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.Insights"
  echo "rules:";     az rest --method GET --url "https://management.azure.com$P/dataCollectionRules?api-version=2023-03-11" --query "value[].name" -o tsv | sed 's/^/  /'
  echo "endpoints:"; az rest --method GET --url "https://management.azure.com$P/dataCollectionEndpoints?api-version=2023-03-11" --query "value[].name" -o tsv | sed 's/^/  /'
  local short="${WS:0:47}"
  for id in "dataCollectionRules/Abstract-Api-DCR-$short" "dataCollectionEndpoints/$WS"; do
    code=$(az rest --method GET --url "https://management.azure.com$P/$id?api-version=2023-03-11" -o none 2>&1 | grep -oE "\(ResourceNotFound\)|Not ?Found" | head -1)
    echo "GET $id -> ${code:-200 (exists)}"
  done
}

cleanup() {
  . "$HERE/runs/$1/state.env"
  log "scratch group $RG and everything in it, after the round 9 proof ($1)" "delete requested (read back below)"
  az group delete -n "$RG" --yes; G=$(az group exists -n "$RG")
  log "scratch group $RG" "deleted (az group exists: $G)"
  az ad app delete --id "$AID"; A=$(az ad app show --id "$AID" --query appId -o tsv 2>/dev/null || true)
  log "Entra (lab tenant): app registration $APP ($AID) and its service principal" "deleted (az ad app show then finds nothing: ${A:-gone})"
  echo "group exists: $G; app: ${A:-gone}"
}

case "$1" in
fresh)   prep r9-fresh abs-r9-trim && deploy r9-fresh "$2" 1 && R7_RUN=r9-fresh python3 "$HERE/r7_verify.py" readback && apiread r9-fresh ;;
upgrade) prep r9-upgrade abs-r9-upg && deploy r9-upgrade "$2" 1 && apiread r9-upgrade && deploy r9-upgrade "$3" 2 && apiread r9-upgrade ;;
apiread) apiread "$2" ;;
cleanup) cleanup "$2" ;;
*) echo "fresh | upgrade | apiread | cleanup"; exit 2 ;;
esac
