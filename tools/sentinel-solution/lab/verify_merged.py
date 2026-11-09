#!/usr/bin/env python3
"""Lab only, read-only. Count where one merged-solution send landed, table by table, and run Microsoft's content over it.

  verify_merged.py <workspace-customer-id> <lanes-run-id> <lanes sent-at ISO UTC> <solution-run-id> <solution sent-at>

Rows that carry the Abstract event id (the Abstract and ASim tables) are counted by run id. Rows in Microsoft's own tables
carry no id, so they are counted by TimeGenerated, which the lanes set to the send time (CommonSecurityLog, Syslog and
AWSCloudTrail, within 2 s of <sent-at>) or to the arrival time (CrowdStrikeHostsV2_CL, within 3 minutes after it).
Each zero is retried 3 times, 60 s apart, before it is reported, because Log Analytics can answer a confident 0 for data
that is there.
"""
import json
import subprocess
import sys
import time

WS, RUN, SENT, SOLRUN, SOLSENT = sys.argv[1:6]
AFTER = f"| where ingestion_time() > datetime({SENT}) - 5m"
WIN = f"| where TimeGenerated between (datetime({SENT}) - 2s .. datetime({SENT}) + 2s)"
SOLWIN = f"| where TimeGenerated between (datetime({SOLSENT}) - 2s .. datetime({SOLSENT}) + 2s)"
ARRIVAL = f"| where TimeGenerated between (datetime({SENT}) .. datetime({SENT}) + 3m)"


def q(label, kql, retry_zero=True):
    rows = []
    for attempt in range(4):
        r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", WS, "--analytics-query", kql, "-t", "P2D", "-o", "json"],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"### {label}\nKQL: {kql}\nERROR {r.stderr.strip()[:500]}\n")
            return None
        rows = json.loads(r.stdout or "[]")
        for row in rows:
            row.pop("TableName", None)
        zero = not rows or all(str(row.get("n", "")) in ("0", "") for row in rows)
        if not (retry_zero and zero) or attempt == 3:
            break
        time.sleep(60)
    print(f"### {label}\nKQL: {kql}\n{json.dumps(rows)}\n")
    return rows


ASIM = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs",
        "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
        "ASimUserManagementActivityLogs"]
LANE = f"extract(@'^{RUN}-([a-z0-9]+-[a-z0-9]+|[a-z0-9]+)-\\d+$', 1, AbstractId)"

# Where the lane events landed
q("AbstractEventLogs_CL, this run, by sender lane", f"AbstractEventLogs_CL {AFTER} | extend AbstractId = coalesce(tostring(column_ifexists('id', '')), tostring(acs_id)) "
  f"| where AbstractId startswith '{RUN}-' | summarize n = count() by lane = {LANE}")
q("Every ASim table, Abstract rows of this run, by table and sender lane", f"union isfuzzy=true {', '.join(ASIM)} {AFTER} "
  f"| extend AbstractId = tostring(AdditionalFields.AbstractEventId) | where AbstractId startswith '{RUN}-' | summarize n = count() by Type, lane = {LANE}")
q("CommonSecurityLog, Abstract rows, by vendor and product", f"CommonSecurityLog {WIN} | where CollectorHostName == 'Abstract' "
  "| summarize n = count(), src = countif(isnotempty(SourceIP)), act = countif(isnotempty(DeviceAction)) by DeviceVendor, DeviceProduct")
q("Syslog, Abstract rows, by process", f"Syslog {WIN} | where CollectorHostName == 'Abstract' | summarize n = count() by ProcessName")
q("AWSCloudTrail", f"AWSCloudTrail {WIN} | summarize n = count() by EventName, UserIdentityType")
q("CrowdStrikeHostsV2_CL", f"CrowdStrikeHostsV2_CL {ARRIVAL} | summarize n = count(), host = countif(isnotempty(Hostname))")
q("OktaV2_CL, with DomainName", f"OktaV2_CL {SOLWIN} | summarize n = count() by DomainName, EventOriginalType")
q("AbstractLake_CL is Auxiliary (query API returns 0 by design; read through /search)", "print n = 'see /search'", retry_zero=False)
q("DCRLogErrors since the send", f"DCRLogErrors {AFTER} | summarize n = count() by OperationName, tostring(Message)", retry_zero=False)
q("DCRLogErrors in the last day", "DCRLogErrors | where TimeGenerated > ago(1d) | summarize n = count(), lastSeen = max(TimeGenerated) by OperationName", retry_zero=False)

# Double counting: the firewall vendors in CommonSecurityLog must not also be Abstract rows in ASimNetworkSessionLogs or the Abstract table
q("Double count: CSL lane events in ASimNetworkSessionLogs or AbstractEventLogs_CL (expect 0 outside CommonSecurityLog)",
  f"union isfuzzy=true (CommonSecurityLog {WIN} | where CollectorHostName == 'Abstract' and DeviceVendor in ('Palo Alto Networks', 'Cisco', 'Check Point', 'Fortinet') "
  "| summarize n = count() by t = 'CommonSecurityLog'), "
  f"(ASimNetworkSessionLogs {AFTER} | where tostring(AdditionalFields.AbstractEventId) startswith '{RUN}-cef' or tostring(AdditionalFields.AbstractEventId) startswith '{RUN}-acs' "
  "| summarize n = count() by t = 'ASimNetworkSessionLogs'), "
  f"(AbstractEventLogs_CL {AFTER} | extend AbstractId = coalesce(tostring(column_ifexists('id', '')), tostring(acs_id)) "
  f"| where AbstractId startswith '{RUN}-cef' or AbstractId startswith '{RUN}-acs' | summarize n = count() by t = 'AbstractEventLogs_CL')",
  retry_zero=False)
q("Check Point CEF header (expect DeviceVendor 'Check Point' on all 15)",
  f"CommonSecurityLog {WIN} | where CollectorHostName == 'Abstract' and (DeviceVendor has 'Check Point' or DeviceProduct has 'Check Point' or DeviceVendor in ('', 'SmartDefense')) "
  "| summarize n = count(), act = countif(isnotempty(DeviceAction)) by DeviceVendor, DeviceProduct")

# Microsoft's content, unchanged
q("_Im_NetworkSession over the CSL firewalls", f"_Im_NetworkSession(starttime = datetime({SENT}) - 1m, endtime = now()) "
  "| where EventVendor in ('Palo Alto', 'Check Point', 'Cisco', 'Fortinet') | summarize n = count() by EventVendor, EventProduct")
q("_Im_Dhcp", f"_Im_Dhcp(starttime = datetime({SENT}) - 1m, endtime = now()) | summarize n = count() by EventVendor, EventType, EventResult")
q("_Im_UserManagement", f"_Im_UserManagement(starttime = datetime({SENT}) - 1m, endtime = now()) | summarize n = count() by EventVendor, EventType")
q("_Im_Authentication sshd via Syslog", f"_Im_Authentication(starttime = datetime({SENT}) - 1m, endtime = now()) | where EventProduct has 'OpenSSH' "
  "| summarize n = count() by EventProduct, EventResult")
q("_Im_AlertEvent (built-in)", f"_Im_AlertEvent(starttime = datetime({SENT}) - 1m, endtime = now()) | summarize n = count() by EventVendor")
q("ASimAlertEventLogs, Abstract findings of this run", f"ASimAlertEventLogs {AFTER} | where tostring(AdditionalFields.AbstractEventId) startswith '{RUN}-' "
  "| summarize n = count() by EventSeverity")
q("OktaSSO (Okta Single Sign-On parser)", f"OktaSSO {SOLWIN} | summarize n = count() by eventType_s")
q("Analytics rule as Microsoft ships it: AWSCloudTrail - Login to AWS Management Console without MFA (its where clauses)",
  f"AWSCloudTrail {WIN} | where EventName == 'ConsoleLogin' | extend MFAUsed = tostring(parse_json(AdditionalEventData).MFAUsed), "
  "LoginResult = tostring(parse_json(ResponseElements).ConsoleLogin) | where MFAUsed !~ 'Yes' and LoginResult =~ 'Success' "
  "| summarize n = count() by UserIdentityType")

# The solution's own batch (send_test_events.py): auth, netsession, lake, okta, nolane
q("Solution batch: AbstractEventLogs_CL (expect only -nolane)", f"AbstractEventLogs_CL {AFTER} | where tostring(data_stream.dataset) == '{SOLRUN}' | summarize n = count() by acs_id")
q("Solution batch: ASim tables", f"union isfuzzy=true {', '.join(ASIM)} {AFTER} | where tostring(AdditionalFields.AbstractDataset) == '{SOLRUN}' | summarize n = count() by Type")
q("ASim_AbstractEvent (the deployed parser), this run's rows by source table",
  f"ASim_AbstractEvent | where TimeGenerated > ago(2h) | where AbstractEventId startswith '{RUN}-' or AbstractDataset == '{SOLRUN}' "
  f"or (AbstractSourceTable in ('CommonSecurityLog', 'Syslog', 'AWSCloudTrail') and TimeGenerated between (datetime({SENT}) - 2s .. datetime({SENT}) + 2s)) "
  "| summarize n = count(), ids = dcount(AbstractEventId) by AbstractSourceTable")
