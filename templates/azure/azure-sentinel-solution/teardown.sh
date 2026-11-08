#!/usr/bin/env bash
# Remove the Abstract Security for Microsoft Sentinel LAB resource group. Does nothing without --yes.
#   ./teardown.sh            shows what would be deleted
#   ./teardown.sh --yes      deletes the resource group abstract-sentinel-solution-lab and everything in it
# It touches nothing else: not the Key Vault abssentv20425, not the lab Entra app, not any other resource group.
# The workspace is deleted with the group; Azure keeps a deleted workspace recoverable for 14 days.
set -euo pipefail
RG="abstract-sentinel-solution-lab"
SUB="507fb9e4-adf6-4813-aee4-793198e23390"
az account set --subscription "$SUB"
echo "Resource group $RG in subscription $SUB contains:"
az resource list -g "$RG" --query "[].{type:type,name:name}" -o table
if [ "${1:-}" != "--yes" ]; then
  echo; echo "Nothing deleted. Run: $0 --yes"; exit 0
fi
az group delete -n "$RG" --yes --no-wait
echo "Deletion of $RG started (az group show -n $RG to follow it)."
