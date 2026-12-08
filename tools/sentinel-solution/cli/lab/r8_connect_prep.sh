#!/usr/bin/env bash
# Portal Connect test of the API connector, stage 1: a new group, workspace and Sentinel, and the published api-connector
# template (runs/r8-connect/api-connector.json, fetched from absec-destinations). No Abstract key is used here.
set -uo pipefail
export PATH=/opt/homebrew/bin:$PATH
D="$(cd "$(dirname "$0")" && pwd)/runs/r8-connect"; [ ! -f "$D/state.env" ] || { echo "already prepared"; exit 1; }
TS=$(date -u +%m%d%H%M); RG="abs-r8-connect-$TS"; WS="abs-r8-connect-ws-$TS"
printf 'RG=%s\nWS=%s\n' "$RG" "$WS" | tee "$D/state.env"
az group create -n "$RG" -l eastus --tags purpose=r8-connect-test --query properties.provisioningState -o tsv || exit 1
az monitor log-analytics workspace create -g "$RG" -n "$WS" -l eastus --query provisioningState -o tsv || exit 1
WID=$(az monitor log-analytics workspace show -g "$RG" -n "$WS" --query id -o tsv)
az rest --method PUT --url "https://management.azure.com$WID/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-09-01" --body '{"properties":{}}' --query name -o tsv || exit 1
for n in 1 2 3 4 5 6; do
  date -u +"attempt $n start %FT%TZ"
  if az deployment group create -g "$RG" -n "r8-api-connector-$n" --template-file "$D/api-connector.json" --parameters workspace="$WS" location=eastus \
    --query "{state:properties.provisioningState,duration:properties.duration}" -o json 2> "$D/deploy-$n.err"; then exit 0; fi
  cat "$D/deploy-$n.err"
  grep -q "InvalidOutputTable" "$D/deploy-$n.err" || exit 1   # only the new-workspace table delay is retried
  sleep 60
done
exit 1
