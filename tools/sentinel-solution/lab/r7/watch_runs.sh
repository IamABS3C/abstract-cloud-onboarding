#!/usr/bin/env bash
# Capture every run of the two playbooks started after $1 (UTC ISO) into evidence/601-auto-<workflow>-<run>.json.
SINCE=$1; RG=abs-r7-fallback-1205; SUB=507fb9e4-adf6-4813-aee4-793198e23390
cd "$(dirname "$0")/.."
for pb in Abstract-Verdict Abstract-Enrich-Incident; do
  for run in $(az rest --method get --url "https://management.azure.com/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.Logic/workflows/$pb/runs?api-version=2019-05-01" --query "value[?properties.startTime>'$SINCE' && properties.status!='Running'].name" -o tsv); do
    f=evidence/601-auto-$pb-$run.json; [ -f "$f" ] && continue
    ../../../.venv/bin/python r7/capture_run.py $RG $pb $f $run | head -1
  done
done
