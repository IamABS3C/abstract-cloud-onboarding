#!/usr/bin/env python3
"""Lab only, read-only. Count where one merged-solution send landed, table by table, and run Microsoft's content over it.

  verify_merged.py <workspace-customer-id> <run-id> <sent-at ISO UTC>

Every table is counted on rows ingested after <sent-at>, so rows from earlier lab runs never count. Rows that carry the
Abstract event id (the ASim tables) are also counted by run id. Each zero is retried 3 times, 60 s apart, before it is
reported, because Log Analytics can answer a confident 0 for data that is there.
"""
import json
import subprocess
import sys
import time

WS, RUN, SENT = sys.argv[1], sys.argv[2], sys.argv[3]
AFTER = f"| where ingestion_time() > datetime({SENT})"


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
        zero = not rows or all(str(v) in ("0", "") for row in rows for k, v in row.items() if k in ("n",))
        if not (retry_zero and zero) or attempt == 3:
            break
        time.sleep(60)
    print(f"### {label}\nKQL: {kql}\n{json.dumps(rows)}\n")
    return rows


ASIM = ["ASimAuditEventLogs", "ASimAuthenticationEventLogs", "ASimDnsActivityLogs", "ASimFileEventLogs", "ASimNetworkSessionLogs",
        "ASimProcessEventLogs", "ASimRegistryEventLogs", "ASimWebSessionLogs", "ASimAlertEventLogs", "ASimDhcpEventLogs",
        "ASimUserManagementActivityLogs"]

# Where the events landed
q("AbstractEventLogs_CL, this run, by lane", f"AbstractEventLogs_CL {AFTER} | where tostring(['id']) startswith '{RUN}' or acs_id startswith '{RUN}' "
  "| extend lane = extract(@'^[^-]+-([a-z0-9]+-?[a-z0-9]*)-\\d+$', 1, coalesce(tostring(['id']), acs_id)) | summarize n = count() by lane")
q("Every ASim table, Abstract rows of this run, by table", f"union isfuzzy=true {', '.join(ASIM)} {AFTER} "
  f"| where tostring(AdditionalFields.AbstractEventId) startswith '{RUN}' | summarize n = count() by Type, EventVendor")
q("CommonSecurityLog, Abstract rows, by vendor and product", f"CommonSecurityLog {AFTER} | where CollectorHostName == 'Abstract' "
  "| summarize n = count(), src = countif(isnotempty(SourceIP)), act = countif(isnotempty(DeviceAction)) by DeviceVendor, DeviceProduct")
q("Syslog, Abstract rows, by process", f"Syslog {AFTER} | where CollectorHostName == 'Abstract' | summarize n = count() by ProcessName")
q("AWSCloudTrail", f"AWSCloudTrail {AFTER} | summarize n = count() by EventName, UserIdentityType")
q("CrowdStrikeHostsV2_CL", f"CrowdStrikeHostsV2_CL {AFTER} | summarize n = count(), host = countif(isnotempty(Hostname))")
q("OktaV2_CL, with DomainName", f"OktaV2_CL {AFTER} | summarize n = count() by DomainName, EventOriginalType")
q("DCRLogErrors since the send", f"DCRLogErrors {AFTER} | summarize n = count() by OperationName, tostring(Message)", retry_zero=False)
q("DCRLogErrors in the last day", "DCRLogErrors | where TimeGenerated > ago(1d) | summarize n = count(), last = max(TimeGenerated) by OperationName", retry_zero=False)

# Double counting: the firewall vendors in CommonSecurityLog must not also be Abstract rows in ASimNetworkSessionLogs
q("Double count: CSL firewall vendors also in ASimNetworkSessionLogs (expect 0 ASim rows)",
  f"union isfuzzy=true (CommonSecurityLog {AFTER} | where CollectorHostName == 'Abstract' and DeviceVendor in ('Palo Alto Networks', 'Cisco', 'Check Point', 'Fortinet') "
  "| summarize n = count() by t = 'CommonSecurityLog'), "
  f"(ASimNetworkSessionLogs {AFTER} | where tostring(AdditionalFields.AbstractEventId) startswith '{RUN}' "
  "| where EventVendor has_any ('Palo Alto', 'Cisco', 'Check Point', 'Fortinet') or EventProduct has_any ('PAN', 'ASA', 'Check Point', 'Forti') "
  "| summarize n = count() by t = 'ASimNetworkSessionLogs'), "
  f"(AbstractEventLogs_CL {AFTER} | where tostring(['id']) startswith '{RUN}-cef' or tostring(['id']) startswith '{RUN}-acs' | summarize n = count() by t = 'AbstractEventLogs_CL')",
  retry_zero=False)
q("Check Point CEF header (expect DeviceVendor 'Check Point' on every row)",
  f"CommonSecurityLog {AFTER} | where CollectorHostName == 'Abstract' and (DeviceVendor has 'Check Point' or DeviceProduct has 'Check Point' or DeviceVendor == '' or DeviceVendor == 'SmartDefense') "
  "| summarize n = count() by DeviceVendor, DeviceProduct")

# Microsoft's content, unchanged
q("_Im_NetworkSession over the CSL firewalls", f"_Im_NetworkSession(starttime = datetime({SENT}), endtime = now()) "
  "| where EventVendor in ('Palo Alto', 'Check Point', 'Cisco', 'Fortinet') | summarize n = count() by EventVendor, EventProduct")
q("_Im_Dhcp", f"_Im_Dhcp(starttime = datetime({SENT}), endtime = now()) | summarize n = count() by EventVendor, EventType, EventResult")
q("_Im_UserManagement", f"_Im_UserManagement(starttime = datetime({SENT}), endtime = now()) | summarize n = count() by EventVendor, EventType")
q("_Im_Authentication sshd via Syslog", f"_Im_Authentication(starttime = datetime({SENT}), endtime = now()) | where EventProduct has 'OpenSSH' "
  "| summarize n = count() by EventProduct, EventResult")
q("_Im_AlertEvent (built-in)", f"_Im_AlertEvent(starttime = datetime({SENT}), endtime = now()) | summarize n = count() by EventVendor")
q("ASimAlertEventLogs, Abstract findings of this run", f"ASimAlertEventLogs {AFTER} | where tostring(AdditionalFields.AbstractEventId) startswith '{RUN}' "
  "| summarize n = count() by EventSeverity")
q("_Im_Dns", f"_Im_Dns(starttime = datetime({SENT}), endtime = now()) | summarize n = count() by EventVendor, EventProduct")
q("OktaSSO (Okta Single Sign-On parser)", f"OktaSSO {AFTER} | summarize n = count() by eventType_s")
q("Analytics rule as Microsoft ships it: AWSCloudTrail - Login to AWS Management Console without MFA",
  f"AWSCloudTrail {AFTER} | where EventName == 'ConsoleLogin' | extend MFAUsed = tostring(parse_json(AdditionalEventData).MFAUsed), "
  "LoginResult = tostring(parse_json(ResponseElements).ConsoleLogin) | where MFAUsed !~ 'Yes' and LoginResult =~ 'Success' "
  "| summarize n = count() by UserIdentityType")
