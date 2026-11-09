#!/usr/bin/env bash
# Lab only: run the deployed content's own queries (both analytics rules and the connector status query), exactly as
# they are in content.json, against a workspace. Read-only.
#   lab/run_content_queries.sh <workspace-customer-id>
set -uo pipefail
WS="$1"; HERE="$(cd "$(dirname "$0")/../../../templates/azure/azure-destination-sentinel-solution" && pwd)"
python3 - "$HERE/content/content.json" <<'PY' > /tmp/.abs_queries.$$
import json, sys
t = json.load(open(sys.argv[1]))
for r in t["resources"]:
    p = r.get("properties", {})
    if r["type"].endswith("/alertRules"):
        print(json.dumps({"label": "rule: " + p["displayName"], "q": p["query"].replace("ago(lookback)", "ago(1d)")}))
    if r["type"].endswith("dataConnectorDefinitions"):
        print(json.dumps({"label": "connector IsConnectedQuery", "q": p["connectorUiConfig"]["connectivityCriteria"][0]["value"][0]}))
        print(json.dumps({"label": "connector lastDataReceivedQuery", "q": p["connectorUiConfig"]["dataTypes"][0]["lastDataReceivedQuery"]}))
PY
while IFS= read -r line; do
  label="$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["label"])' "$line")"
  q="$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["q"])' "$line")"
  echo "### $label  (rule lookback widened from 1h to 1d for the lab run only)"
  az monitor log-analytics query -w "$WS" --analytics-query "$q" -t P1D -o json 2>&1 | head -60
  echo
done < /tmp/.abs_queries.$$
rm -f /tmp/.abs_queries.$$
