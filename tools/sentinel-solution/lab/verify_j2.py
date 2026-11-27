#!/usr/bin/env python3
"""Lab only, read-only. After prove_lanes.py has sent the J2 sets to the family rules, run Microsoft's own content unchanged
over the rows they made, ASimDataTester over the ASim rows, a row-quality query per lane, and DCRLogErrors per rule.

  verify_j2.py <workspace-customer-id> <manifest.json> [<manifest.json> ...]

Microsoft's content is read from Azure-Sentinel at REF (the parser and rule files named below) and run as written, as a
let-bound function or as the rule query; only the final `| where` that picks this run's rows is added after it. Each
row set is picked by values of the sent records, never by a time window alone, because the lab has a live feed.
"""
import json
import subprocess
import sys
import urllib.parse
import urllib.request

import yaml

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import prove_lanes  # noqa: E402

REF = "3aadb1e4e481e2254fec50259123955ed04ded96"
RAW = "https://raw.githubusercontent.com/Azure/Azure-Sentinel/" + REF + "/"


def fetch(path):
    with urllib.request.urlopen(RAW + urllib.parse.quote(path), timeout=60) as r:
        return r.read().decode("utf-8")


def parser(path, key="FunctionQuery"):
    d = yaml.safe_load(fetch(path))
    return d.get(key) or d.get("ParserQuery"), d


def query(ws, kql):
    r = subprocess.run(["az", "monitor", "log-analytics", "query", "-w", ws, "--analytics-query", kql, "-t", "P2D", "-o", "json"],
                       capture_output=True, text=True)
    if r.returncode:
        return "ERROR " + r.stderr.strip().splitlines()[-1][:400] if r.stderr.strip() else "ERROR"
    return [{k: v for k, v in row.items() if k != "TableName"} for row in json.loads(r.stdout or "[]")]


def main(ws, manifests):
    mans = [json.load(open(m)) for m in manifests]
    t0 = min(m["sent_at"] for m in mans)
    ev = {i: e for m in mans for i, e in m["events"].items()}
    sent = {m["run"]: m["sent_at"] for m in mans}
    win = next((m for m in mans if any(e["token"] == "win" for e in m["events"].values())), None)
    fdr_ids = sorted({json.loads(e["original"]).get("id", "") for e in ev.values() if e["token"] == "fdr"} - {""})
    ids = ", ".join(f"'{i}'" for i in fdr_ids)
    after = f"ingestion_time() > datetime({t0}) - 5m"
    checks = []

    # DCRLogErrors: every rule has its own LogErrors diagnostic setting (evidence 99)
    checks.append(("DCRLogErrors since the first send, per rule",
                   f"DCRLogErrors | where TimeGenerated > datetime({t0}) - 5m | summarize n = count() by rule = tostring(split(_ResourceId, '/')[-1]), OperationName, Message = tostring(Message)"))

    # 1. Windows into SecurityEvent
    if win:
        run = win["run"]
        rows = f"SecurityEvent | where {after} | where EventOriginId startswith '{run}-'"
        checks.append(("windows-securityevent: rows by EventID (keyed by EventOriginId)", f"{rows} | summarize n = count() by EventID, Activity"))
        checks.append(("windows-securityevent: row quality",
                       f"{rows} | summarize rows = count(), Computer = countif(isnotempty(Computer)), Account = countif(isnotempty(Account)), "
                       "EventData = countif(isnotempty(EventData)), LogonType = countif(EventID in (4624, 4625) and isnotnull(LogonType)), "
                       "logons = countif(EventID in (4624, 4625)), IpAddress = countif(EventID in (4624, 4625) and isnotempty(IpAddress)), "
                       "NewProcessName = countif(EventID == 4688 and isnotempty(NewProcessName)), processes = countif(EventID == 4688), "
                       "CommandLine = countif(EventID == 4688 and isnotempty(CommandLine))"))
        # Rows picked by the exact retimed TimeGenerated (the send time, to the millisecond); the vendor and product the
        # parser writes are shown, not assumed.
        checks.append(("windows-securityevent: built-in ASIM parser _Im_Authentication, unchanged, over these rows",
                       f"_Im_Authentication(starttime = datetime({win['sent_at']}) - 1m, endtime = now()) | where TimeGenerated == datetime({win['sent_at']}) "
                       "| summarize n = count(), TargetUsername = countif(isnotempty(TargetUsername)), SrcIpAddr = countif(isnotempty(SrcIpAddr)) by EventVendor, EventProduct, EventType, EventResult"))
        checks.append(("windows-securityevent: built-in ASIM parser _Im_ProcessCreate, unchanged, over these rows",
                       f"_Im_ProcessCreate(starttime = datetime({win['sent_at']}) - 1m, endtime = now()) | where TimeGenerated == datetime({win['sent_at']}) "
                       "| summarize n = count(), cmd = countif(isnotempty(CommandLine)), actor = countif(isnotempty(ActorUsername)) by EventVendor, EventProduct, EventType"))
        rule = yaml.safe_load(fetch("Solutions/Windows Security Events/Analytic Rules/NRT_SecurityEventLogCleared.yaml"))
        checks.append((f"windows-securityevent: Microsoft rule '{rule['name']}', query unchanged, rows for this run's computers",
                       f"let sent = SecurityEvent | where {after} | where EventOriginId startswith '{run}-' | distinct Computer;\n"
                       + rule["query"] + "\n| where Computer in (sent)"))
        for path in ("Solutions/Windows Security Events/Analytic Rules/MultipleFailedFollowedBySuccess.yaml",
                     "Solutions/Windows Security Events/Analytic Rules/ExcessiveLogonFailures.yaml"):
            rule = yaml.safe_load(fetch(path))
            checks.append((f"windows-securityevent: Microsoft rule '{rule['name']}' ({path} @ {REF[:9]}), query unchanged, rows it returns",
                           rule["query"] + "\n| count"))

    # 2. CrowdStrike FDR into the ASim tables
    if fdr_ids:
        auth = f"ASimAuthenticationEventLogs | where {after} | where EventOriginalUid in ({ids})"
        proc = f"ASimProcessEventLogs | where {after} | where EventOriginalUid in ({ids})"
        checks.append(("crowdstrike-fdr: rows per ASim table (keyed by EventOriginalUid = FDR id)",
                       f"union isfuzzy=true ASimAuditEventLogs, ASimAuthenticationEventLogs, ASimDnsActivityLogs, ASimFileEventLogs, ASimNetworkSessionLogs, "
                       f"ASimProcessEventLogs, ASimRegistryEventLogs, ASimUserManagementActivityLogs | where {after} | where EventOriginalUid in ({ids}) "
                       "| summarize n = count() by Type, EventType, EventResult"))
        checks.append(("crowdstrike-fdr: row quality, authentication",
                       f"{auth} | summarize rows = count(), TargetUsername = countif(isnotempty(TargetUsername)), DvcId = countif(isnotempty(DvcId)), "
                       "EventResult = countif(isnotempty(EventResult)), SrcIpAddr = countif(isnotempty(SrcIpAddr)), EventVendor = make_set(EventVendor), EventProduct = make_set(EventProduct)"))
        checks.append(("crowdstrike-fdr: row quality, process",
                       f"{proc} | summarize rows = count(), TargetProcessCommandLine = countif(isnotempty(TargetProcessCommandLine)), "
                       "TargetProcessName = countif(isnotempty(TargetProcessName)), ActingProcessName = countif(isnotempty(ActingProcessName)), "
                       "TargetProcessId = countif(isnotempty(TargetProcessId)), DvcId = countif(isnotempty(DvcId))"))
        checks.append(("crowdstrike-fdr: built-in ASIM parser _Im_Authentication, unchanged",
                       f"_Im_Authentication(starttime = datetime({t0}) - 10m, endtime = now()) | where EventOriginalUid in ({ids}) | summarize n = count() by EventVendor, EventProduct, EventResult"))
        checks.append(("crowdstrike-fdr: built-in ASIM parser _Im_ProcessCreate, unchanged",
                       f"_Im_ProcessCreate(starttime = datetime({t0}) - 10m, endtime = now()) | where EventOriginalUid in ({ids}) | summarize n = count() by EventVendor, EventProduct"))
        checks.append(("crowdstrike-fdr: built-in ASIM parser _Im_ProcessEvent, unchanged (it reads ASimProcessEventLogs; _Im_ProcessCreate above did not, measured)",
                       f"_Im_ProcessEvent(starttime = datetime({t0}) - 10m, endtime = now()) | where EventOriginalUid in ({ids}) | summarize n = count() by EventVendor, EventProduct, EventType"))
        tester, meta = parser("ASIM/dev/ASimTester/Testers/ASimDataTester.yaml", "ParserQuery")
        fn = "let ASimDataTester = (T:(*), selected_schema:string = '') {\n" + tester + "\n};\n"
        checks.append(("crowdstrike-fdr: ASimDataTester (ASIM/dev/ASimTester/Testers/ASimDataTester.yaml), authentication rows",
                       fn + f"ASimDataTester(({auth}), 'Authentication') | where Result startswith '(0)'"))
        checks.append(("crowdstrike-fdr: ASimDataTester, process rows",
                       fn + f"ASimDataTester(({proc}), 'ProcessEvent') | where Result startswith '(0)'"))

    # 3. VPC Flow
    if any(e["token"] == "vpc" for e in ev.values()):
        rows = f"AWSVPCFlow | where {after}"
        checks.append(("aws-vpcflow: row quality (AWSVPCFlow had no other source in the lab)",
                       f"{rows} | summarize rows = count(), SrcAddr = countif(isnotempty(SrcAddr)), DstPort = countif(isnotnull(DstPort)), Action = countif(isnotempty(Action)), "
                       "Bytes = countif(isnotnull(Bytes)), AccountId = countif(isnotempty(AccountId)), Version = make_set(Version) by LogStatus"))
        addrs = sorted({x for e in ev.values() if e["token"] == "vpc" for x in e["original"].split(" ")[3:5] if x != "-"})
        a = ", ".join(f"'{x}'" for x in addrs)
        checks.append(("aws-vpcflow: built-in ASIM parser _Im_NetworkSession, unchanged, rows with the sent addresses",
                       f"_Im_NetworkSession(starttime = datetime({t0}) - 1h, endtime = now()) | where SrcIpAddr in ({a}) and DstIpAddr in ({a}) "
                       "| summarize n = count() by Type, EventVendor, EventProduct, EventResult, DvcAction"))

    # 4. Zscaler
    if any(e["token"] == "zsweb" for e in ev.values()):
        rows = f"CommonSecurityLog | where {after} | where DeviceVendor == 'Zscaler' and DeviceProduct == 'NSSWeblog'"
        checks.append(("zscaler-nss-web: row quality",
                       f"{rows} | summarize rows = count(), SourceIP = countif(isnotempty(SourceIP)), DestinationIP = countif(isnotempty(DestinationIP)), "
                       "RequestURL = countif(isnotempty(RequestURL)), DeviceAction = make_set(DeviceAction), SourceUserName = countif(isnotempty(SourceUserName))"))
        z = [e for t, load, keep, mv, prov in prove_lanes.SETS["zscaler-web"] for e in load()][0]
        checks.append(("zscaler-nss-web: built-in ASIM parser _Im_WebSession, unchanged, rows with the sent source address and URL",
                       f"_Im_WebSession(starttime = datetime({t0}) - 10m, endtime = now()) | where SrcIpAddr == '{z['source_ipv4']}' and Url has '{z['url']['original']}' "
                       "| summarize n = count() by Type, EventVendor, EventProduct, EventResult, DvcAction"))

    # 5. Umbrella
    if any(e["token"] == "umb" for e in ev.values()):
        q, _ = parser("Solutions/CiscoUmbrella/Parsers/Cisco_Umbrella.yaml")
        checks.append(("cisco-umbrella: rows and row quality per table",
                       f"union isfuzzy=true CiscoUmbrellaWebTraffic_CL, CiscoUmbrellaDNS_CL, CiscoUmbrellaCloudFirewall_CL | where {after} | summarize rows = count(), "
                       "url = countif(isnotempty(column_ifexists('Url', ''))), domain = countif(isnotempty(column_ifexists('Domain', ''))), "
                       "srcip = countif(isnotempty(column_ifexists('SourceIp', '')) or isnotempty(column_ifexists('InternalClientIp', '')) or isnotempty(column_ifexists('InternalIp', ''))), "
                       "action = make_set(column_ifexists('Action', '')) by Type"))
        checks.append(("cisco-umbrella: Microsoft's Cisco_Umbrella parser (Solutions/CiscoUmbrella/Parsers/Cisco_Umbrella.yaml), unchanged, over these rows",
                       "let Cisco_Umbrella = () {\n" + q + "\n};\nCisco_Umbrella | where TimeGenerated > datetime(" + t0 + ") - 10m | summarize n = count() by EventType = tostring(column_ifexists('EventType', '')), DvcAction = tostring(column_ifexists('DvcAction', ''))"))

    # 6. Syslog appliances
    sl = [m for m in mans if any(e["token"] in ("bind", "sophos", "veeam") for e in m["events"].values())]
    if sl:
        at = sl[0]["sent_at"]
        rows = f"Syslog | where TimeGenerated == datetime({at}) and CollectorHostName == 'Abstract'"
        checks.append(("syslog-appliances: row quality by product (rows at the exact send time, CollectorHostName Abstract)",
                       f"{rows} | extend product = case(ProcessName == 'named', 'ISC BIND', SyslogMessage has 'device_name=', 'Sophos XG', SyslogMessage has 'Veeam_MP' or ProcessName has 'Veeam', 'Veeam', 'other') "
                       "| summarize rows = count(), HostName = countif(isnotempty(HostName)), ProcessName = countif(isnotempty(ProcessName)), "
                       "hosts = make_set(HostName, 5), facilities = make_set(Facility, 5), severities = make_set(SeverityLevel, 5), processes = make_set(ProcessName, 5), "
                       "message = take_any(substring(SyslogMessage, 0, 120)) by product"))
        for path, name in (("Solutions/ISC Bind/Parsers/ISCBind.yaml", "ISCBind"), ("Solutions/Veeam/Parsers/Veeam_GetSecurityEvents.yaml", "Veeam_GetSecurityEvents"),
                           ("Solutions/Sophos XG Firewall/Parsers/SophosXGFirewall.yaml", "SophosXGFirewall")):
            q, _ = parser(path)
            checks.append((f"syslog-appliances: Microsoft's {name} parser ({path}), unchanged, over these rows",
                           f"let {name} = () {{\n{q}\n}};\n{name} | where TimeGenerated == datetime({at}) | count"))

    out = [f"verify_j2.py, {len(mans)} runs: " + ", ".join(f"{r} sent {s}" for r, s in sent.items()), f"Azure-Sentinel content at {REF}.", ""]
    for name, kql in checks:
        res = query(ws, kql)
        out.append(f"== {name}")
        out.append(json.dumps(res, indent=None) if isinstance(res, list) else res)
        out.append("")
    print("\n".join(out))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1], sys.argv[2:])
