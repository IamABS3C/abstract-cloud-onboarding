#!/usr/bin/env bash
# Lab only. Redeploys the e2e v2 DCR with the lake route on (category "flow" -> AbstractLake_CL, Auxiliary plan) and the
# one-copy exclusion, waits for the DCR change to settle, sends one tagged batch, and polls verify_e2e.py --excluded --lake.
set -euo pipefail
cd "$(dirname "$0")"
REPO=$(git rev-parse --show-toplevel)
az deployment group create -g abstract-sentinel-qa1-e2e-v2 -n abstract-sentinel-destination \
  --template-file "$REPO/templates/azure/azure-destination-sentinel/azuredeploy.json" \
  --parameters principalId=bf987b07-10c4-4614-a7d7-f8e2d5a968f8 enableAsim=true "asimSchemas=['*']" excludeAsimFromAbstractTable=true \
               lakeTableName=AbstractLake_CL "lakeCategories=['flow']" lakeRetentionDays=30 \
  --query properties.provisioningState -o tsv
echo "deployed $(date -u +%H:%M:%S); waiting 20 minutes for the DCR change to reach every ingestion node"
sleep 1200
python3 -I abstract_feed.py ../live-run-v1.1/e2e-v2/kit-e2e-collector.secret.json ../live-run-v1.1/e2e-v2/feed-ledger-lake.jsonl --per-schema 10 | cut -c1-90
WS=$(grep wsid= ../live-run-v1.1/e2e-v2-ids.txt | cut -d= -f2)
end=$(( $(date +%s) + 1800 ))
until python3 -I verify_e2e.py "$WS" ../live-run-v1.1/e2e-v2/feed-ledger-lake.jsonl --excluded --lake AbstractLake_CL > ../live-run-v1.1/e2e-v2/verify-lake.txt 2>&1 || [ "$(date +%s)" -gt "$end" ]; do sleep 90; done
cat ../live-run-v1.1/e2e-v2/verify-lake.txt
