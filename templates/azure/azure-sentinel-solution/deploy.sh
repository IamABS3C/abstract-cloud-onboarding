#!/usr/bin/env bash
# Deploy Abstract Security for Microsoft Sentinel into a resource group.
#   ./deploy.sh RESOURCE_GROUP [--parameters @file.json | NAME=VALUE ...]          preview only (what-if), changes nothing
#   ./deploy.sh RESOURCE_GROUP --yes [--parameters @file.json | NAME=VALUE ...]    deploy
# On a brand-new workspace with ASIM on, Azure can refuse the first Data Collection Rule with InvalidOutputTable
# because Microsoft Sentinel creates the ASim tables a minute or two after onboarding. When that happens this
# script waits 3 minutes and deploys once more with the same inputs; the second run completes it.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 1 ] || { sed -n '2,7p' "$0"; exit 2; }
rg="$1"; shift
yes=0; args=()
for a in "$@"; do if [ "$a" = "--yes" ]; then yes=1; else args+=("$a"); fi; done
name="abstract-sentinel-solution-$(date -u +%Y%m%d%H%M%S)"
if [ "$yes" -eq 0 ]; then
  exec az deployment group what-if -g "$rg" -n "$name" --template-file "$here/mainTemplate.json" "${args[@]+"${args[@]}"}"
fi
run() {
  az deployment group create -g "$rg" -n "$1" --template-file "$here/mainTemplate.json" "${args[@]+"${args[@]}"}" \
    --query "{state:properties.provisioningState, correlationId:properties.correlationId, outputs:properties.outputs}" -o json
}
if out="$(run "$name" 2>&1)"; then echo "$out"; exit 0; fi
echo "$out" >&2
if grep -q "InvalidOutputTable" <<<"$out"; then
  echo "InvalidOutputTable: the ASim tables are not there yet on this new workspace. Waiting 3 minutes, then deploying again." >&2
  sleep 180
  run "${name}-rerun"
else
  exit 1
fi
