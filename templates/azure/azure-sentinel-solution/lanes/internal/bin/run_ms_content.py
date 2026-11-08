#!/usr/bin/env python3
"""Lab only: run Microsoft's published queries verbatim, from Azure-Sentinel at the pinned ref, reading the lane output.

Two modes. --native: against the real table (needs events sent after the lanes DCR). Default: the table name is bound by a
`let` to the lane transform over rows already in AbstractEventLogs_CL, so the rule text is unchanged but the rows did not
pass through the DCR. That is a logic check only and is labelled so in the output.
usage: WS=<workspace id> run_ms_content.py <Azure-Sentinel clone> [--native] [--min 180]"""
import json, os, subprocess, sys
from pathlib import Path
import yaml
HERE = Path(__file__).resolve().parent.parent.parent
repo = Path(sys.argv[1]); native = "--native" in sys.argv
mins = sys.argv[sys.argv.index("--min") + 1] if "--min" in sys.argv else "180"
CAT = {l["name"]: l for l in json.load(open(HERE / "native-lanes.generated.json"))["lanes"]}
RULES = [
    ("CommonSecurityLog", "csl-acs", "Solutions/CiscoASA/Analytic Rules/CiscoASA-ThreatDetectionMessage.yaml"),
    ("Syslog", "syslog", "Solutions/Syslog/Analytic Rules/ssh_potentialBruteForce.yaml"),
    ("AWSCloudTrail", "aws-cloudtrail", "Solutions/Amazon Web Services/Analytic Rules/AWS_ConsoleLogonWithoutMFA.yaml"),
]
EXTRA = [
    ("connector tile: Fortinet via AMA", "CommonSecurityLog", "csl-acs", "CommonSecurityLog |where DeviceVendor =~ 'Fortinet' |where DeviceProduct =~ 'Fortigate' |extend sent_by_ama = column_ifexists('CollectorHostName','') |where isnotempty(sent_by_ama) | summarize LastLogReceived = max(TimeGenerated) | project IsConnected = LastLogReceived > ago(30d)"),
]
def table_let(table, lane):
    kql = CAT[lane]["transformKql"]
    return f"let source = AbstractEventLogs_CL | where TimeGenerated > ago({mins}m) | extend ['type']=acs_type, ['id']=acs_id;\nlet {table} = ({kql.strip()} | extend _ResourceId='');\n"
def run(label, table, lane, q):
    full = (table_let(table, lane) if not native else "") + q
    r = subprocess.run(["az","monitor","log-analytics","query","-w",os.environ["WS"],"--analytics-query",full,"-t","P2D","-o","json"],capture_output=True,text=True)
    if r.returncode: print(f"[{label}] ERROR {r.stderr[:500]}"); return
    rows = json.loads(r.stdout or "[]"); print(f"[{label}] mode={'native' if native else 'logic (let over catch-all, not through DCR)'} rows={len(rows)} {json.dumps(rows[:2])[:400]}")
for table, lane, path in RULES:
    d = yaml.safe_load(open(repo / path)); run(d["name"], table, lane, d["query"])
for label, table, lane, q in EXTRA: run(label, table, lane, q)
