#!/usr/bin/env bash
# Lab only: count where one tagged test batch landed. Read-only.
#   lab/verify.sh <workspace-customer-id> <run-id> [okta-uuid]
# Each query is printed before its result. Zeros are retried 3 times, 60 s apart, before they are reported.
set -uo pipefail
WS="$1"; RUN="$2"; OKTA_UUID="${3:-1fb96305-da3c-11ee-a94d-1d87109dfcdf}"

q() {   # analytics-plan tables, through the /query API
  local label="$1" kql="$2" out tries=0
  echo "### $label"; echo "KQL: $kql"
  while :; do
    out="$(az monitor log-analytics query -w "$WS" --analytics-query "$kql" -t P1D -o json 2>&1)"
    tries=$((tries+1))
    if ! grep -q '"n": "0"\|"n": 0\|^\[\]$' <<<"$out" || [ "$tries" -ge 4 ]; then break; fi
    echo "  (zero on try $tries, retrying in 60 s)"; sleep 60
  done
  echo "$out"; echo
}

s() {   # Auxiliary (lake) tables answer only through the /search API
  local label="$1" kql="$2"
  echo "### $label (via /search)"; echo "KQL: $kql"
  az rest --method post --resource https://api.loganalytics.io \
    --url "https://api.loganalytics.io/v1/workspaces/$WS/search?timespan=P1D" \
    --body "$(python3 -c 'import json,sys; print(json.dumps({"query": sys.argv[1]}))' "$kql")" \
    --query "tables[0].rows" -o json 2>&1
  echo
}

ASIM="ASimAuditEventLogs, ASimAuthenticationEventLogs, ASimDnsActivityLogs, ASimFileEventLogs, ASimNetworkSessionLogs, ASimProcessEventLogs, ASimRegistryEventLogs, ASimWebSessionLogs"

q "AbstractEventLogs_CL rows for this run (expect only ${RUN}-nolane)" \
  "AbstractEventLogs_CL | where tostring(data_stream.dataset) == '$RUN' | summarize n = count() by acs_id"
q "AbstractEventLogs_CL total for this run" \
  "AbstractEventLogs_CL | where tostring(data_stream.dataset) == '$RUN' | summarize n = count()"
q "ASim tables, Abstract rows for this run, by table and event" \
  "union isfuzzy=true $ASIM | where tostring(AdditionalFields.AbstractDataset) == '$RUN' | summarize n = count() by Type, Id = tostring(AdditionalFields.AbstractEventId)"
q "_Im_Authentication (Microsoft's built-in ASIM parser) for this run" \
  "_Im_Authentication(starttime = ago(1d)) | where tostring(AdditionalFields.AbstractDataset) == '$RUN' | summarize n = count() by EventProduct, TargetUsername, EventResult"
q "_Im_NetworkSession for this run" \
  "_Im_NetworkSession(starttime = ago(1d)) | where tostring(AdditionalFields.AbstractDataset) == '$RUN' | summarize n = count() by EventProduct, SrcIpAddr, DstIpAddr, DstPortNumber"
q "_Im_AuditEvent for this run" \
  "_Im_AuditEvent(starttime = ago(1d)) | where tostring(AdditionalFields.AbstractDataset) == '$RUN' | summarize n = count() by EventProduct, Operation"
q "OktaV2_CL rows for the Okta sample record received in the last day" \
  "OktaV2_CL | where EventOriginalUid == '$OKTA_UUID' | summarize n = count(), lastTime = max(TimeGenerated), received = max(_TimeReceived) by EventOriginalType, ActorUsername, SrcIpAddr, EventResult, ActorDisplayName"
q "Microsoft's OktaSSO parser over OktaV2_CL (Okta Single Sign-On solution)" \
  "OktaSSO | where uuid_g == '$OKTA_UUID' or tostring(column_ifexists('uuid_s', '')) == '$OKTA_UUID' | summarize n = count() by eventType_s, actor_alternateId_s, client_ipAddress_s, outcome_result_s"
q "ASim_AbstractEvent, this run's distinct events by table (Okta scoped by its uuid; OktaV2_CL carries no run tag, so the window is the last ${OKTA_WINDOW:-45m})" \
  "ASim_AbstractEvent | where AbstractDataset == '$RUN' or (AbstractSourceTable == 'OktaV2_CL' and EventType == 'application.lifecycle.update' and tostring(column_ifexists('EventOriginalUid','')) == '$OKTA_UUID' and TimeGenerated > ago(${OKTA_WINDOW:-45m})) | summarize rows = count(), ids = dcount(AbstractEventId), Sources = make_set(AbstractSourceTable)"
s "AbstractLake_CL rows for this run (expect only ${RUN}-lake)" \
  "AbstractLake_CL | where tostring(data_stream.dataset) == '$RUN' | project acs_id, TimeGenerated, message"
q "DCRLogErrors in the last day" \
  "DCRLogErrors | summarize n = count() by OperationName, Message"
