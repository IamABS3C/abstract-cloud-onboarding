#!/usr/bin/env python3
"""Lab only, read-only, no secret. Judge the lanes on the REAL tables after a send through the lanes DCR.
Run about 15 minutes after send_lanes.py, and the send at least 20 minutes after the last DCR change (last: 2026-11-08T10:49:53Z).
usage: verify_native.py [<minutes back, default 60>] [<Azure-Sentinel clone for rule text>]"""
import json, subprocess, sys
from pathlib import Path
import yaml
WS = "b4c9de61-654f-4993-b020-dc0adf299e97"
MINS = sys.argv[1] if len(sys.argv) > 1 else "60"
REPO = Path(sys.argv[2]) if len(sys.argv) > 2 else None
W = f"| where TimeGenerated > ago({MINS}m)"
def q(label, kql):
    for attempt in range(3):             # field and table reads can return a confident empty; retry before believing it
        r = subprocess.run(["az","monitor","log-analytics","query","-w",WS,"--analytics-query",kql,"-t","P2D","-o","json"],capture_output=True,text=True)
        if r.returncode: print(f"[{label}] ERROR {r.stderr[:400]}"); return
        rows = json.loads(r.stdout or "[]")
        if rows: break
    print(f"[{label}] rows={len(rows)} {json.dumps(rows[:6])[:900]}")
q("control: Abstract table", f"AbstractEventLogs_CL {W} | count")
q("DCR errors", f"DCRLogErrors {W} | summarize count() by OperationName, tostring(Message) | take 10")
q("CSL per vendor", f"CommonSecurityLog {W} | summarize n=count(), src=countif(isnotempty(SourceIP)), act=countif(isnotempty(DeviceAction)), simple=countif(isnotempty(SimplifiedDeviceAction)), computer=countif(isnotempty(Computer)), addl=countif(isnotempty(AdditionalExtensions)), collector=countif(isnotempty(CollectorHostName)) by DeviceVendor, DeviceProduct")
q("CSL PAN columns", f"CommonSecurityLog {W} | where DeviceVendor == 'Palo Alto Networks' | project DeviceProduct, Activity, DeviceEventClassID, DeviceAction, SimplifiedDeviceAction, SourceIP, DestinationPort, ApplicationProtocol, DeviceCustomString1Label, DeviceCustomString1, FlexString2, ExtID, ExternalID, Computer | take 3")
q("Syslog", f"Syslog {W} | summarize n=count(), fac=countif(isnotempty(Facility)), msg=countif(isnotempty(SyslogMessage)) by ProcessName | order by n desc | take 8")
q("AWSCloudTrail", f"AWSCloudTrail {W} | summarize n=count(), ip=countif(isnotempty(SourceIpAddress)), acct=countif(isnotempty(RecipientAccountId)) by EventName, UserIdentityType")
q("CrowdStrikeHostsV2_CL", f"CrowdStrikeHostsV2_CL {W} | summarize n=count(), id=countif(isnotempty(DeviceId)), host=countif(isnotempty(Hostname))")
q("ASimAlertEventLogs", f"ASimAlertEventLogs {W} | summarize n=count() by EventSeverity")
q("ASimDhcpEventLogs", f"ASimDhcpEventLogs {W} | summarize n=count() by EventType, EventResult")
q("ASimUserManagement", f"ASimUserManagementActivityLogs {W} | summarize n=count() by EventType")
# Microsoft content, unchanged. Positive controls for each lane.
q("_Im_NetworkSession (PAN/Check Point/ASA/Fortinet via CSL)", f"_Im_NetworkSession(starttime=ago({MINS}m), endtime=now()) | where EventVendor in ('Palo Alto','Check Point','Cisco','Fortinet') | summarize n=count() by EventVendor, EventProduct")
q("Infoblox parser on Syslog", f"Infoblox {W} | summarize n=count() by ProcessName, Log_Type | take 8")
q("_Im_AlertEvent", f"_Im_AlertEvent(starttime=ago({MINS}m), endtime=now()) | summarize n=count() by EventVendor")
q("_Im_UserManagement", f"_Im_UserManagement(starttime=ago({MINS}m), endtime=now()) | summarize n=count() by EventType, EventVendor")
q("_Im_Authentication sshd via Syslog", f"_Im_Authentication(starttime=ago({MINS}m), endtime=now()) | where EventProduct has 'OpenSSH' or EventProduct has 'Linux' or TargetAppName has 'ssh' | summarize n=count() by EventProduct, EventResult | take 8")
q("CrowdStrikeApi parser", f"CrowdStrikeApi {W} | summarize n=count() by Type | take 8")
q("ASA 733100 as Microsoft's rule reads it", f"CommonSecurityLog {W} | where isempty(CommunicationDirection) | where DeviceEventClassID == '733100' | summarize n=count() by DeviceVendor, DeviceProduct")
q("Duplicate check: same vendor in CSL and in ASim NetworkSession", f"union isfuzzy=true (CommonSecurityLog {W} | where DeviceVendor in ('Palo Alto Networks','Cisco','Check Point','Fortinet') | summarize n=count() | extend t='CSL'), (ASimNetworkSessionLogs {W} | where tostring(AdditionalFields.AbstractEventId) != '' | summarize n=count() | extend t='ASimNetworkSession Abstract rows')")
if REPO:
    for table, path in [("Rule", "Solutions/Amazon Web Services/Analytic Rules/AWS_ConsoleLogonWithoutMFA.yaml"),("Rule", "Solutions/CiscoASA/Analytic Rules/CiscoASA-ThreatDetectionMessage.yaml"),("Rule", "Solutions/Syslog/Analytic Rules/ssh_potentialBruteForce.yaml")]:
        d = yaml.safe_load(open(REPO / path)); q(d["name"], d["query"])
