#!/bin/bash
# Round 5 finish: deploy each piece that had never run live, once, into the scratch group abs-r5-pb-1205 (workspace
# abs-r5-pb-ws with Sentinel and vault $KV holding the ACME API key). Writes one JSON line per piece to evidence 405.
# The abstract-destination piece creates an INACTIVE destination in ACME (k5ZkaL1zrx, owner-approved for demos); the
# caller deletes it afterwards. Never touches abstract-sentinel-solution-lab.
set -u
cd "$(dirname "$0")/../../../.."
RG=abs-r5-pb-1205; WS=abs-r5-pb-ws; KV=${KV:?}; OUT=tools/sentinel-solution/lab/evidence/405-never-live-pieces.jsonl
P=templates/azure/_pieces/azure-destination-sentinel-solution
LOG=tools/sentinel-solution/lab/r5/created-objects.md
dep() { # id template params...
  local id=$1 t=$2; shift 2
  local s=$(date -u +%FT%TZ)
  local r=$(az deployment group create -g $RG -n abstract-piece-$id --template-file "$t" --parameters "$@" \
     --query "{state:properties.provisioningState,resources:length(properties.outputResources),types:properties.outputResources[].id}" -o json 2>/tmp/abs-r5-dep-$id.err)
  local rc=$?
  python3 - "$id" "$s" "$rc" "$r" /tmp/abs-r5-dep-$id.err >> $OUT <<'PY'
import json,sys,datetime
i,s,rc,r,ef=sys.argv[1:]
try: d=json.loads(r)
except Exception: d={}
types=sorted({x.split('/providers/')[-1].rsplit('/',1)[0] if '/providers/' in x else x for x in (d.get('types') or [])})
err=open(ef).read()[-1200:] if rc!='0' else ''
print(json.dumps({"piece":i,"started":s,"ended":datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),"exit":int(rc),"state":d.get("state"),"resources":d.get("resources"),"types":types,"error":err}))
PY
  echo "$id rc=$rc $(tail -1 $OUT | cut -c1-200)"
}
for w in workbook-operations workbook-detection-response workbook-cost-value workbook-assessment; do dep $w $P/$w/azuredeploy.json workspace=$WS; done
dep api-connector $P/api-connector/azuredeploy.json workspace=$WS
dep hub-okta $P/hub-okta/azuredeploy.json workspaceName=$WS
dep discovery-azure templates/azure/azure-destination-sentinel-discovery/azuredeploy.json workspaceName=$WS days=7
