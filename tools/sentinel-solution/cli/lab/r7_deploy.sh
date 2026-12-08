#!/usr/bin/env bash
# Real deployment of Round 7's pushed full template (commit 41487ebc) into a new scratch group, twice. No Abstract key, no
# Abstract account id, createAbstractDestination false: nothing here can reach an Abstract tenant.
#   r7_deploy.sh prep            group and throwaway app
#   r7_deploy.sh grant           the documented Sentinel automation grant, parameters, what-if
#   r7_deploy.sh deploy <n>      deployment number n; state, timing, and the exact ARM errors on failure
#   r7_deploy.sh fresh <template> <n> <template|pre>   a brand-new group, app and workspace, one deployment; who makes the automation grant
# R7_RUN names the folder under runs/ (default r7-deploy); R7_TAG is added to the group, workspace and app names.
# shellcheck disable=SC1090,SC1091  # the state file is written by this script
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
HERE="$(cd "$(dirname "$0")" && pwd)"; D="$HERE/runs/${R7_RUN:-r7-deploy}"; ST="$D/state.env"
[ -f "$ST" ] && . "$ST"
case "$1" in
prep)
  [ ! -f "$ST" ] || { echo "already prepared"; exit 1; }
  TS=$(date -u +%m%d%H%M)${R7_TAG:-}; RG="abs-r7-deploy-$TS"; WS="abs-r7-deploy-ws-$TS"; APP="abs-r7-deploy-app-$TS"
  az group create -n "$RG" -l eastus --tags purpose=r7-template-proof --query properties.provisioningState -o tsv || exit 1
  printf 'RG=%s\nWS=%s\nAPP=%s\n' "$RG" "$WS" "$APP" > "$ST"
  AID=$(az ad app create --display-name "$APP" --sign-in-audience AzureADMyOrg --query appId -o tsv) || exit 1
  printf 'AID=%s\n' "$AID" >> "$ST"
  OID=$(az ad sp create --id "$AID" --query id -o tsv) || exit 1
  printf 'OID=%s\n' "$OID" >> "$ST"
  ;;
grant)
  # R7_GRANT=template: as the portal form does, the template makes the Sentinel automation grant itself, in the same
  # deployment as the automation rules. Anything else: the grant is made here, ahead of the deployment (the control).
  # R7_GRANT=none: no grant at all, with the playbook automation rules still asked for (round 10: what a command-line
  # deployment does without the role).
  if [ "${R7_GRANT:-pre}" = pre ]; then
    az role assignment create --assignee-object-id 31c38730-0e5f-46bc-9524-bb44feda62a5 --assignee-principal-type ServicePrincipal \
      --role "Microsoft Sentinel Automation Contributor" --scope "/subscriptions/$(az account show --query id -o tsv)/resourceGroups/$RG" --query "{grant:name,at:createdOn}" -o tsv || exit 1
  fi
  python3 - "$D/parameters.json" "$WS" "$OID" "${R7_GRANT:-pre}" "$(az ad sp show --id 98785600-1bb7-4fb9-b9fa-19afe2c8a360 --query id -o tsv)" <<'P'
import json, os, sys
out, ws, oid, grant, sentinel = sys.argv[1:]
p = dict(createWorkspace=True, workspaceName=ws, appMode="Existing", principalId=oid, fallbackTable="whenNeeded",
         nativeVendors=["okta", "csl-cef", "aws-cloudtrail"], laneFamilies=["csl", "cloud"],
         deployDataPlane=True, deployContent=True, deployDataConnectors=True, deployParsers=True, deployAnalyticsRules=True,
         deployHuntingQueries=True, deployWorkbooks=True, deployAutomationRules=True, deployPlaybooks=True,
         deployPlaybookAutomationRules=True, enableAutomationRules=False, deployApiConnector=True, keyVaultMode="None",
         createAbstractDestination=False)
if os.environ.get("R7_HUB") == "1":
    p.update(installContentHubSolutions=True)
if grant == "template":
    p.update(grantSentinelAutomationRole=True, sentinelAutomationPrincipalId=sentinel)
json.dump({"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#", "contentVersion": "1.0.0.0",
           "parameters": {k: {"value": v} for k, v in p.items()}}, open(out, "w"), indent=1)
P
  az deployment group what-if -g "$RG" -n r7-full-1 --template-file "$D/azuredeploy.json" --parameters @"$D/parameters.json" --no-pretty-print -o json > "$D/whatif.json" 2> "$D/whatif.err"
  echo "what-if exit $?"; head -c 3000 "$D/whatif.err"
  python3 -c "
import json,collections;d=json.load(open('$D/whatif.json'));print(collections.Counter(c['changeType'] for c in d['changes']))"
  ;;
deploy)
  N="$2"; S=$(date +%s); date -u +"start %FT%TZ"
  az deployment group create -g "$RG" -n "r7-full-$N" --template-file "$D/azuredeploy.json" --parameters @"$D/parameters.json" -o json > "$D/deploy-$N.json" 2> "$D/deploy-$N.err"; rc=$?
  date -u +"end %FT%TZ"; echo "az exit $rc, wall clock $(( $(date +%s) - S )) s"
  az deployment group show -g "$RG" -n "r7-full-$N" --query "{state:properties.provisioningState,duration:properties.duration,timestamp:properties.timestamp,error:properties.error}" -o json
  if [ $rc -ne 0 ]; then
    cat "$D/deploy-$N.err"
    for x in $(az deployment group list -g "$RG" --query "[?properties.provisioningState=='Failed'].name" -o tsv); do
      echo "== failed deployment $x"; az deployment operation group list -g "$RG" -n "$x" --query "[?properties.provisioningState=='Failed'].{r:properties.targetResource.id,m:properties.statusMessage}" -o json; done
  fi
  exit $rc ;;
fresh)
  # One of n independent runs of a fixed template: its own folder, group, app and workspace, the same settings.
  # template: no grant beforehand, the template makes it (60 s for the new throwaway app itself to replicate in Entra).
  # pre: the grant is made here and left 10 minutes (the control).
  T="$2"; K="$3"; export R7_HUB=1 R7_GRANT="${4:?template or pre}" R7_RUN="r7-fresh-$K" R7_TAG="-$K"; F="$HERE/runs/$R7_RUN"
  case "$R7_GRANT" in template) W=60 ;; pre) W=600 ;; *) echo "template or pre"; exit 2 ;; esac
  [ ! -e "$F" ] || { echo "$F exists"; exit 1; }
  mkdir -p "$F"; cp "$T" "$F/azuredeploy.json"; shasum -a 256 "$F/azuredeploy.json"
  bash "$0" prep && bash "$0" grant && sleep "$W"; R=$?
  [ $R -eq 0 ] && { bash "$0" deploy 1; R=$?; }
  . "$F/state.env"   # the deployment scripts' status, outputs and logs, kept before Azure removes them
  for n in $(az deployment-scripts list -g "$RG" --query "[].name" -o tsv); do
    { az deployment-scripts show -g "$RG" --name "$n" --query "{name:name,state:provisioningState,status:status,outputs:outputs}" -o json
      az deployment-scripts show-log -g "$RG" --name "$n" --query "value[0].log" -o tsv; } > "$F/script-$n.txt" 2>&1; echo "saved script-$n.txt"; done
  exit $R ;;
esac
