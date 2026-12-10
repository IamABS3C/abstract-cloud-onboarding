#!/usr/bin/env bash
# Proof of the 1.2.2 solution template (the template changed only in descriptions and script comments) in the lab subscription. No Abstract key, no Abstract
# account id, createAbstractDestination false: nothing here reaches an Abstract tenant. Reuses r7_deploy.sh (grant,
# deploy) and r7_verify.py (readback) with their own run folders, as r9_trim.sh does.
#   r12_arm.sh fresh   <rebuilt template>                     new group abs-r12-v122-<ts>: one deployment, read back
#   r12_arm.sh upgrade <published template> <rebuilt template> new group abs-r12-v122u-<ts>: published, then rebuilt over it
#   r12_arm.sh norole  <rebuilt template>                     new group abs-r12-v122n-<ts>: deployPlaybookAutomationRules on,
#                                                              no Sentinel automation role granted, what a command line gets
#   r12_arm.sh whatif                                         the ARM guide's what-if in a group of its own, then deleted
#   r12_arm.sh cleanup <run>                                  delete the run's group and app, one call each, and read them back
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
  az group create -n "$RG" -l eastus --tags purpose=r12-installer-1-2-0 --query properties.provisioningState -o tsv || exit 1
  log "scratch group $RG (eastus) for the 1.2.2 template proof ($run); the template creates workspace $WS in it" created
  AID=$(az ad app create --display-name "$APP" --sign-in-audience AzureADMyOrg --query appId -o tsv) || exit 1
  OID=$(az ad sp create --id "$AID" --query id -o tsv) || exit 1
  log "Entra (lab tenant): app registration $APP ($AID) and its service principal, no secret, the template's principalId for $run" created
  printf 'RG=%s\nWS=%s\nAPP=%s\nAID=%s\nOID=%s\n' "$RG" "$WS" "$APP" "$AID" "$OID" > "$D/state.env"
}

deploy() {   # $1 run, $2 template, $3 deployment number, $4 grant mode (template | none)
  local D="$HERE/runs/$1"
  cp "$2" "$D/azuredeploy.json"; shasum -a 256 "$D/azuredeploy.json"
  if [ "$3" = 1 ]; then R7_RUN="$1" R7_HUB=1 R7_GRANT="$4" bash "$HERE/r7_deploy.sh" grant || return 1; sleep 60
  else
    . "$D/state.env"
    az deployment group what-if -g "$RG" -n "r7-full-$3" --template-file "$D/azuredeploy.json" --parameters @"$D/parameters.json" --no-pretty-print -o json > "$D/whatif-$3.json" 2> "$D/whatif-$3.err"
    echo "what-if $3 exit $?"
    python3 -c "
import json,collections;d=json.load(open('$D/whatif-$3.json'));print(collections.Counter(c['changeType'] for c in d['changes']))
for c in d['changes']:
    if c['changeType'] in ('Delete','Create'): print(' ', c['changeType'], c['resourceId'].split('/providers/',1)[1])"
  fi
  R7_RUN="$1" bash "$HERE/r7_deploy.sh" deploy "$3"
}

records() {   # every deployment record in the group: name, state, templateHash (for the installer's versions check)
  . "$HERE/runs/$1/state.env"
  az deployment group list -g "$RG" --query "[].{name:name,state:properties.provisioningState,hash:properties.templateHash}" -o json > "$HERE/runs/$1/records.json"
  cat "$HERE/runs/$1/records.json"
}

cleanup() {
  . "$HERE/runs/$1/state.env"
  log "scratch group $RG and everything in it, after the 1.2.2 proof ($1)" "delete requested (read back below)"
  az group delete -n "$RG" --yes; G=$(az group exists -n "$RG")
  log "scratch group $RG" "deleted (az group exists: $G)"
  az ad app delete --id "$AID"; A=$(az ad app show --id "$AID" --query appId -o tsv 2>/dev/null || true)
  log "Entra (lab tenant): app registration $APP ($AID) and its service principal" "deleted (az ad app show then finds nothing: ${A:-gone})"
  echo "group exists: $G; app: ${A:-gone}"
}

case "$1" in
fresh)   prep r12-fresh abs-r12-v122 && deploy r12-fresh "$2" 1 template && R7_RUN=r12-fresh python3 "$HERE/r7_verify.py" readback; records r12-fresh ;;
upgrade) prep r12-upgrade abs-r12-v122u && deploy r12-upgrade "$2" 1 template && deploy r12-upgrade "$3" 2 template; records r12-upgrade ;;
norole)  prep r12-norole abs-r12-v122n && deploy r12-norole "$2" 1 none; records r12-norole
         . "$HERE/runs/r12-norole/state.env"
         az deployment operation group list -g "$RG" -n r7-full-1 --query "[].{r:properties.targetResource.resourceName,s:properties.provisioningState}" -o table
         echo "automation rules:"; az rest --method GET --url "https://management.azure.com/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.OperationalInsights/workspaces/$WS/providers/Microsoft.SecurityInsights/automationRules?api-version=2024-09-01" --query "value[].properties.displayName" -o tsv
         echo "playbooks:"; az resource list -g "$RG" --resource-type Microsoft.Logic/workflows --query "[].name" -o tsv ;;
whatif)  # the ARM guide's read-only what-if on this template (docs/public/sentinel-arm), in its own group, deleted after
         W="$HERE/runs/r12-whatif"; mkdir -p "$W"; TS=$(date -u +%m%d%H%M); RG="abs-r12-whatif-$TS"
         az group create -n "$RG" -l eastus --tags purpose=r12-arm-guide-whatif -o none || exit 1
         log "scratch group $RG (eastus, workspace abs-r12-wi-ws with Microsoft Sentinel, for the ARM guide's read-only what-if)" created
         az monitor log-analytics workspace create -g "$RG" -n abs-r12-wi-ws -l eastus -o none
         ID=$(az monitor log-analytics workspace show -g "$RG" -n abs-r12-wi-ws --query id -o tsv)
         az rest --method put --url "https://management.azure.com$ID/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01" --body '{"properties":{}}' -o none
         sed -e 's/<your-sentinel-workspace>/abs-r12-wi-ws/' -e 's/<abstract-app-object-id>/5fd5d286-445d-4b0a-85e4-f437d74e352f/' "$REPO/docs/public/sentinel-arm/files/checkpoint.parameters.json" > "$W/cp.json"
         ok=1; for i in 1 2 3 4; do az deployment group what-if -g "$RG" -n azure-destination-sentinel-solution --template-file "$REPO/templates/azure/azure-destination-sentinel-solution/azuredeploy.json" --parameters @"$W/cp.json" --no-pretty-print > "$W/whatif.json" 2> "$W/whatif.err" && { ok=0; break; }; tail -2 "$W/whatif.err"; sleep 20; done
         echo "what-if rc=$ok"
         log "scratch group $RG and everything in it, after the what-if was recorded (nothing was deployed)" "delete requested (read back below)"
         az group delete -n "$RG" --yes; G=$(az group exists -n "$RG"); log "scratch group $RG" "deleted (az group exists: $G)"; echo "$RG exists: $G"
         exit $ok ;;
records) records "$2" ;;
cleanup) cleanup "$2" ;;
*) echo "fresh | upgrade | norole | records | cleanup"; exit 2 ;;
esac
