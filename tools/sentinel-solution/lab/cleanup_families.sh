#!/usr/bin/env bash
# Lab only. Undo a lane-family proof (lab-families.parameters.json) in the solution lab: delete the six family Data
# Collection Rules (their role assignments first) and the vendor tables only the family lanes created, then redeploy the
# main rule from lab-merged.parameters.json so the lab is back on the one-rule shape. Prints what it removes.
#
#   cleanup_families.sh <resource-group> <workspace-name> <azuredeploy.json>
set -euo pipefail
rg="$1"; ws="$2"; template="$3"
here="$(cd "$(dirname "$0")" && pwd)"
for fam in csl syslog windows cloud endpoint saas; do
  id="$(az monitor data-collection rule show -g "$rg" -n "abstract-dcr-$fam" --query id -o tsv 2>/dev/null || true)"
  [ -z "$id" ] && { echo "abstract-dcr-$fam: not present"; continue; }
  for ra in $(az role assignment list --scope "$id" --query "[].id" -o tsv); do
    az role assignment delete --ids "$ra" && echo "abstract-dcr-$fam: role assignment removed"
  done
  az monitor data-collection rule delete -g "$rg" -n "abstract-dcr-$fam" --yes && echo "abstract-dcr-$fam: deleted"
done
# Tables only the family lanes create (Microsoft's own tables, OktaV2_CL and CrowdStrikeHostsV2_CL were there before).
for t in CiscoUmbrellaWebTraffic_CL CiscoUmbrellaDNS_CL CiscoUmbrellaCloudFirewall_CL; do
  if az monitor log-analytics workspace table show -g "$rg" --workspace-name "$ws" -n "$t" -o none 2>/dev/null; then
    az monitor log-analytics workspace table delete -g "$rg" --workspace-name "$ws" -n "$t" --yes && echo "$t: deleted"
  else
    echo "$t: not present"
  fi
done
az deployment group create -g "$rg" -n "families-cleanup-$(date -u +%H%M)" --template-file "$template" \
  --parameters @"$here/lab-merged.parameters.json" --parameters deployContent=false \
  --query "{state: properties.provisioningState, mainDataflows: properties.outputs.dataFlowCount.value}" -o json
