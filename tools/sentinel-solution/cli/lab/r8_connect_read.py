#!/usr/bin/env python3
"""Portal Connect test: what exists, read through ARM. Poller connections are reduced to kind, name, dcrConfig and state by az's
own --query, so the auth section never reaches this process or its output.   r8_connect_read.py state"""
import json, subprocess
from pathlib import Path
D = Path(__file__).resolve().parent / "runs" / "r8-connect"
S = dict(l.split("=", 1) for l in (D / "state.env").read_text().split())


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {"error": r.stderr[-400:]}


sub = az("account", "show")["id"]
W = f"/subscriptions/{sub}/resourceGroups/{S['RG']}/providers/Microsoft.OperationalInsights/workspaces/{S['WS']}"
I = f"/subscriptions/{sub}/resourceGroups/{S['RG']}/providers/Microsoft.Insights"
get = lambda p, v, q: az("rest", "--method", "GET", "--url", f"https://management.azure.com{p}?api-version={v}", "--query", q)
print("DCE ", get(f"{I}/dataCollectionEndpoints", "2023-03-11", "value[].{name:name,id:properties.immutableId,url:properties.logsIngestion.endpoint,state:properties.provisioningState}"))
print("DCR ", get(f"{I}/dataCollectionRules", "2023-03-11", "value[].{name:name,id:properties.immutableId,dce:properties.dataCollectionEndpointId,out:properties.dataFlows[].outputStream,state:properties.provisioningState}"))
for t in ("AbstractInsights_CL", "AbstractRules_CL", "AbstractVolume_CL", "AbstractMttx_CL"):
    print("table", get(f"{W}/tables/{t}", "2022-10-01", "{name:name,state:properties.provisioningState,plan:properties.plan,columns:length(properties.schema.columns)}"))
print("connector page", get(f"{W}/providers/Microsoft.SecurityInsights/dataConnectorDefinitions", "2024-09-01", "value[].{name:name,title:properties.connectorUiConfig.title}"))
print("poller connections", get(f"{W}/providers/Microsoft.SecurityInsights/dataConnectors", "2024-09-01", "value[].{kind:kind,name:name,dcr:properties.dcrConfig,active:properties.isActive}"))
