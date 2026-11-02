#!/usr/bin/env bash
# Lab only. Removes everything the seed created in the kit-test workspace, by name. Prints each command first.
#   bash teardown.sh <subscriptionId> <resourceGroup> <workspaceName> <storageAccountName>     (add --yes to run them)
# The seeded rows themselves stay in the tables until retention removes them (custom tables can be deleted with the table).
set -euo pipefail
SUB=$1 RG=$2 WS=$3 SA=$4 RUN=${5:-}
W="https://management.azure.com/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.OperationalInsights/workspaces/$WS"
S="$W/providers/Microsoft.SecurityInsights"
cmds=(
  "az rest --method delete --url $W/dataExports/kitseed-export?api-version=2025-07-01"
  "az storage account delete -g $RG -n $SA --yes"
  "az rest --method delete --url $W/summaryLogs/kitseed_debug_hourly?api-version=2025-07-01"
  "az rest --method delete --url $S/automationRules/0b0e5eed-0000-4000-8000-000000000001?api-version=2025-09-01"
)
for r in kitseed-rule-direct kitseed-rule-parser kitseed-rule-asim kitseed-rule-aws kitseed-rule-watchlist kitseed-rule-disabled; do
  cmds+=("az rest --method delete --url $S/alertRules/$r?api-version=2025-09-01"); done
cmds+=("az rest --method delete --url $S/watchlists/kitseed_vip?api-version=2025-09-01")
for s in kitseed-fortinetfw kitseed-hunt-aws-keys kitseed-hunt-app-exports; do
  cmds+=("az rest --method delete --url $W/savedSearches/$s?api-version=2025-07-01"); done
cmds+=("az monitor data-collection rule delete -g $RG -n abs-kit-dcr-seed --yes")
for t in KitAppAudit_CL KitDebug_CL KitBulkFlow_CL KitDebugSummary_CL; do
  cmds+=("az rest --method delete --url $W/tables/$t?api-version=2025-07-01"); done
cmds+=("az deployment group delete -g $RG -n abs-kit-seed-infra")
for c in "${cmds[@]}"; do echo "$c"; [ "$RUN" = "--yes" ] && eval "$c" || true; done
