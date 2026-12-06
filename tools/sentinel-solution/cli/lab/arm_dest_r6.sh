#!/usr/bin/env bash
# Round 6 row 3: the full template's own Abstract destination path (createAbstractDestination), run with az directly,
# because the tool never passes the abstractApiKey secure parameter (its --parameters-file drops Key Vault references on
# purpose). The key reaches the template only as a Key Vault reference to the scratch vault's secret: it is in no file, no
# command line and no deployment record. Only the csl family is asked for (laneFamilies ["csl"]), so each run makes two
# destinations: NAME and NAME-csl. nativeVendors ["asim-alert"] gives the main rule its findings route (row 4 posts its
# synthetic finding rows through it). Nothing is routed to the destinations from Abstract.
#   bash tools/sentinel-solution/cli/lab/arm_dest_r6.sh <evidence no> <name> <true|false active> <Existing|Create>
set -uo pipefail
N="$1"; NAME="$2"; ACTIVE="$3"; KVMODE="${4:-Existing}"
case "$NAME" in abs-r6-armdest-*) ;; *) echo "the name must start abs-r6-armdest-"; exit 2 ;; esac
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
. "$HERE/state-r6-cli-acme2.env"
[ "$RG" != "abstract-sentinel-solution-lab" ] || { echo "read-only group"; exit 1; }
EV="$REPO/tools/sentinel-solution/lab/evidence/$N-r6-cli-acme2-arm-destination-$NAME.txt"
TPL="$REPO/templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
P="$RUNS/$NAME.parameters.json"
python3 - "$SET" "$P" "$NAME" "$ACTIVE" "$KVMODE" <<'PY'
import json, subprocess, sys
st, out, name, active, kvmode = sys.argv[1:6]
s = json.load(open(st))
kv = s["keyVault"]["name"]; rg = s["resourceGroup"]
sub = subprocess.run(["az", "account", "show", "--query", "id", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
vault_id = f"/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.KeyVault/vaults/{kv}"
p = {
    "createWorkspace": False, "workspaceName": s["workspace"]["name"], "appMode": "Existing",
    "principalId": s["identity"]["objectId"], "abstractClientId": s["identity"]["clientId"],
    "abstractClientSecretUri": f"https://{kv}.vault.azure.net/secrets/{s['keyVault']['clientSecretName']}",
    "deployContent": False, "deployPlaybooks": False, "laneFamilies": ["csl"], "nativeVendors": ["asim-alert", "csl-cef"],
    "keyVaultMode": kvmode, "abstractVendorAccountId": s["abstract"]["vendorAccountId"], "abstractBaseUrl": s["abstract"]["baseUrl"],
    "createAbstractDestination": True, "abstractDestinationName": name, "abstractDestinationActive": active == "true",
}
if kvmode == "Existing":
    p["keyVaultName"] = kv
params = {k: {"value": v} for k, v in p.items()}
params["abstractApiKey"] = {"reference": {"keyVault": {"id": vault_id}, "secretName": s["keyVault"]["apiKeySecretName"]}}
json.dump({"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#", "contentVersion": "1.0.0.0", "parameters": params}, open(out, "w"), indent=1)
PY
{
  echo "# round 6 row 3, full template createAbstractDestination via az, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "# resource group $RG, destination $NAME (and $NAME-csl), active $ACTIVE, keyVaultMode $KVMODE"
  echo "# parameters (the API key is a Key Vault reference, no value):"
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))["parameters"]; [d.pop(k) for k in ("principalId","abstractClientId") if k in d]; print(json.dumps(d,indent=1))' "$P"
  echo "\$ az deployment group create -g $RG -n $NAME --template-file azuredeploy.json --parameters @$NAME.parameters.json"
  az deployment group create -g "$RG" -n "$NAME" --template-file "$TPL" --parameters @"$P" \
    --query "{state:properties.provisioningState, destinations:properties.outputs.abstractDestinations.value, dcrImmutableId:properties.outputs.dataCollectionRuleImmutableId.value, lanes:properties.outputs.laneDataCollectionRules.value[].data_collection_rule_name}" -o json 2>&1 \
    | sed -E 's/("client_secret"[^,}]*)/"client_secret": "(removed)"/'
  echo "# exit code ${PIPESTATUS[0]}"
  echo "# finished $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} >> "$EV" 2>&1
echo "wrote $EV"
