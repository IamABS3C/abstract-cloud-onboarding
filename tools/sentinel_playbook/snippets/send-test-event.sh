# Send one test event through the Logs Ingestion API, as the Abstract app.
# Fill in the five values: the deployment's outputs and the Abstract app's registration.
TENANT_ID="<tenant-id>"
CLIENT_ID="<abstract-app-client-id>"
DCE="<dataCollectionEndpointUrl>"
DCR="<dataCollectionRuleImmutableId>"
STREAM="Custom-AbstractEventLogs_CL"
read -rsp "Abstract app secret: " CLIENT_SECRET; echo

TOKEN=$(printf %s "$CLIENT_SECRET" | curl -s -X POST \
  "https://login.microsoftonline.com/$TENANT_ID/oauth2/v2.0/token" \
  -d grant_type=client_credentials -d client_id="$CLIENT_ID" \
  -d scope=https://monitor.azure.com/.default \
  --data-urlencode client_secret@- | jq -r .access_token)

NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
curl -s -o /dev/null -w "HTTP %{http_code}\n" -X POST \
  "$DCE/dataCollectionRules/$DCR/streams/$STREAM?api-version=2023-01-01" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d "[{\"timestamp\":\"$NOW\",\"acs_type\":\"event\",\"vendor\":\"abstract\",\"product\":\"test\",\"message\":\"Abstract test event $NOW\"}]"
