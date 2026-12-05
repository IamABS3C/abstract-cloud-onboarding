#!/usr/bin/env bash
# Lab only. Where did one run's events land? prove_fallback.sh <resource-group> <workspace> <run-id> <sent-at ISO>
# Counts the run's rows in AbstractEventLogs_CL (by id), OktaV2_CL (by time, a scratch workspace that only this run
# writes) and DCRLogErrors, each queried three times so an empty answer is not taken at its first word.
set -euo pipefail
rg=$1; ws=$2; run=$3; since=$4
cid=$(az monitor log-analytics workspace show -g "$rg" -n "$ws" --query customerId -o tsv)
q() { az monitor log-analytics query -w "$cid" --analytics-query "$1" -o json 2>/dev/null | python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps(r))'; }
for i in 1 2 3; do
  echo "== try $i $(date -u +%H:%M:%SZ)"
  echo -n "AbstractEventLogs_CL: "; q "AbstractEventLogs_CL | where acs_id startswith '$run' | summarize rows=count(), ids=make_set(acs_id)"
  echo -n "OktaV2_CL:            "; q "OktaV2_CL | where TimeGenerated > datetime($since) - 5m | summarize rows=count(), uuids=make_set(column_ifexists('Uuid', column_ifexists('uuid_s', '')))"
  echo -n "DCRLogErrors:         "; q "DCRLogErrors | where TimeGenerated > datetime($since) - 5m | summarize rows=count(), ops=make_set(OperationName), msg=take_any(Message)"
  sleep 20
done
