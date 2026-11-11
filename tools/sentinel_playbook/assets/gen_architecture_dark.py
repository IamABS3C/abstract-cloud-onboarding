"""Dark architecture spec for the playbook, built from gen_specs.architecture('customer') with lanes matching proof.json."""
import json, sys, pathlib, importlib.util
src = pathlib.Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("gs", src / "gen_specs.py")
gs = importlib.util.module_from_spec(spec)
import os; cwd = os.getcwd(); os.chdir(src); spec.loader.exec_module(gs); os.chdir(cwd)
# Only sources with a proof.json source entry (tools/sentinel_playbook/proof.json "sources").
gs.SOURCES = [("Okta", "okta.svg"), ("CrowdStrike", "crowdstrike.png"), ("Check Point", "checkpoint.png"), ("Palo Alto", "paloaltonetworks.svg"),
              ("Fortinet", "fortinet.svg"), ("Cisco", "cisco.svg"), ("F5", "f5.svg"), ("AWS", "amazonwebservices.svg")]
# Every lane below has a measured landing: proof.json sources, facts asim_tables and lake_row_landed.
gs.LANES = [
    ("t1a", "Vendor tables · Microsoft's parsing", "OktaV2_CL, CrowdStrikeHostsV2_CL, with Microsoft's own transform", "c_vendor", True, True),
    ("t1b", "Vendor tables · Abstract mapping", "AWSCloudTrail, built from the original record", "c_vendor", True, True),
    ("t2", "CommonSecurityLog · Syslog", "firewalls, Infoblox, Linux and Nutanix", "c_vendor", True, True),
    ("t3", "ASIM tables (ASim*Logs)", "11 tables · read by Microsoft's _Im_ parsers", "c_asim", True, True),
    ("t4", "AbstractEventLogs_CL", "Analytics · full ACS, minus rows sent above", "c_abs", True, True),
    ("t5", "Lake table (Auxiliary)", "bulk logs · data lake prices", "c_lake", True, True),
]
page = gs.architecture("internal")  # 'internal' keeps every lane listed; all are proven
page["banner"]["title"] = "How Abstract delivers to Microsoft Sentinel"
page["banner"]["subtitle"] = "One destination, one data collection rule, each event in the table Microsoft's content reads"
for n in page["nodes"]:
    if n.get("id") == "dcr":
        n["sublabel"] = "1 stream in · up to 20 flows"
print(json.dumps({"title": "Abstract to Microsoft Sentinel", "theme": "dark", "animate": False, "pages": [page]}, indent=1))
