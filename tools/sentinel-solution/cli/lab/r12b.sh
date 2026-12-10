#!/usr/bin/env bash
# abstract-sentinel 1.2.2, second QA1 proof: the template's createAbstractDestination and then the installer give one
# destination per rule, and the installer's client secret does not pile up without vault read access. QA1 only.
#   r12b.sh setup    <port> <home>   group abs-r12b-<ts>, workspace, Key Vault, app and the QA1 key in the vault, by the tool
#   r12b.sh template <port> <home>   the solution template with createAbstractDestination on QA1 (key read from the vault by
#                                    the deployment's own identity), families cloud and saas, destinations inactive
#   r12b.sh tool <port> <home> install|status|remove   the installer's destination step against QA1
#   r12b.sh creds                    the app's client secret count and key ids (never a value)
#   r12b.sh cleanup                  delete the group, purge the vault, delete and purge the app, read each back
# The QA1 key goes from the keychain into ABSTRACT_API_KEY for one tool command; it is never printed or written.
# shellcheck disable=SC1090
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"; LOG="$REPO/tools/sentinel-solution/lab/r7/created-objects.md"
RUN="$HERE/runs/r12b"; STATE="$RUN/state.env"; mkdir -p "$RUN"
log() { echo "| $(date '+%Y-%m-%d %H:%M') | $1 | $2 | $3 |" >> "$LOG"; }
SUB=507fb9e4-adf6-4813-aee4-793198e23390; QA1=https://api.qa1.abstractsecurity.dev; VENDOR=IXu3wzoGTW
[ "$(az account show --query id -o tsv)" = "$SUB" ] || { echo "not the lab subscription"; exit 1; }
cmd="$1"; shift
[ -f "$STATE" ] && . "$STATE"
AS() { "$HERE/r12_served.sh" run "$PORT" "$H" "$@" --settings "$SET" --no-update-check --no-color --non-interactive; }
qa1() { ABSTRACT_API_KEY="$(security find-generic-password -s abstract-integrations-lab -a profile:QA:api_key -w | tr -d '\n')" AS "$@"; }

case "$cmd" in
  setup)
    PORT="$1"; H="$2"
    TS=$(date -u +%m%d%H%M); RG="abs-r12b-$TS"; WS="abs-r12b-ws"; KV="absr12b$(openssl rand -hex 3)"; APP="abs-r12b-app-$TS"; SET="$RUN/settings.json"
    printf 'RG=%s\nWS=%s\nKV=%s\nAPP=%s\nSET=%s\n' "$RG" "$WS" "$KV" "$APP" "$SET" > "$STATE"
    AS settings new --resource-group "$RG" --workspace "$WS" --location eastus --key-vault "$KV" --vendor-account "$VENDOR" --app-name "$APP" --inactive --file "$SET" || exit 1
    python3 - "$SET" <<'PY'
import json, sys
p = sys.argv[1]; s = json.load(open(p))
s["abstract"]["baseUrl"] = "https://api.qa1.abstractsecurity.dev"; s["abstract"]["active"] = False
json.dump(s, open(p, "w"), indent=2)
PY
    AS workspace install --items resource-group,workspace,sentinel --yes || exit 1
    log "lab subscription" "scratch group $RG (eastus), workspace $WS with Microsoft Sentinel, by abstract-sentinel 1.2.2 for the second QA1 proof" created
    AS playbooks install --items keyvault --yes || exit 1
    log "lab subscription" "Key Vault $KV in $RG" created
    AS identity install --items app --yes || exit 1
    log "Entra (lab tenant)" "app registration $APP, its service principal and one client secret (in $KV)" created
    qa1 abstract install --items abstract-key --yes || exit 1
    log "lab subscription" "the QA1 API key as secret abstract-api-key in $KV" created
    ;;
  template)
    PORT="$1"; H="$2"
    AID=$(python3 -c "import json;print(json.load(open('$SET'))['identity']['clientId'])"); OID=$(python3 -c "import json;print(json.load(open('$SET'))['identity']['objectId'])")
    python3 - "$RUN/template.parameters.json" "$WS" "$KV" "$OID" "$AID" "$QA1" "$VENDOR" "$(az keyvault show -n "$KV" --query id -o tsv)" <<'PY'
import json, sys
out, ws, kv, oid, aid, api, vendor, vault_id = sys.argv[1:]
p = {"createWorkspace": False, "workspaceName": ws, "principalId": oid, "appMode": "Existing",
     "nativeVendors": ["okta", "aws-cloudtrail"], "laneFamilies": ["cloud", "saas"], "fallbackTable": "whenNeeded",
     "deployContent": False, "deployPlaybooks": False, "deployApiConnector": False, "installContentHubSolutions": False,
     "keyVaultMode": "Existing", "keyVaultName": kv, "keyVaultSecretName": "abstract-api-key",
     "createAbstractDestination": True, "abstractDestinationActive": False, "abstractBaseUrl": api, "abstractVendorAccountId": vendor,
     "abstractClientId": aid, "abstractClientSecretUri": f"https://{kv}.vault.azure.net/secrets/abstract-sentinel-client-secret"}
prm = {k: {"value": v} for k, v in p.items()}
# The key itself: a Key Vault reference to the scratch vault's secret, resolved by Resource Manager; never in this file.
prm["abstractApiKey"] = {"reference": {"keyVault": {"id": vault_id}, "secretName": "abstract-api-key"}}
json.dump({"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#", "contentVersion": "1.0.0.0",
           "parameters": prm}, open(out, "w"), indent=1)
PY
    shasum -a 256 "$REPO/templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
    az deployment group create -g "$RG" -n r12b-template --template-file "$REPO/templates/azure/azure-destination-sentinel-solution/azuredeploy.json" \
      --parameters @"$RUN/template.parameters.json" -o json > "$RUN/template-deploy.json" 2> "$RUN/template-deploy.err"; rc=$?
    echo "deployment exit $rc"; tail -c 1500 "$RUN/template-deploy.err"
    log "lab subscription" "solution template deployment r12b-template in $RG (data plane, families cloud and saas, createAbstractDestination on QA1, inactive)" "created (exit $rc)"
    python3 -c "import json;d=json.load(open('$RUN/template-deploy.json'));o=d['properties']['outputs'];print(d['properties']['provisioningState']);print(json.dumps(o.get('abstractDestinations',{}).get('value'),indent=1))" 2>/dev/null
    ;;
  tool)
    PORT="$1"; H="$2"
    case "$3" in install) qa1 abstract install --items destination --yes ;; status) qa1 abstract status ;; remove) qa1 abstract remove --items destination --yes ;; esac ;;
  creds)
    AID=$(python3 -c "import json;print(json.load(open('$SET'))['identity']['clientId'])")
    az ad app credential list --id "$AID" --query "[].{keyId:keyId,name:displayName}" -o json
    echo "count: $(az ad app credential list --id "$AID" --query 'length(@)' -o tsv)"; echo "recorded: $(python3 -c "import json;print(json.load(open('$SET'))['identity'].get('clientSecretKeyId'))")" ;;
  cleanup)
    AID=$(python3 -c "import json;print(json.load(open('$SET'))['identity']['clientId'])")
    OBJ=$(az ad app show --id "$AID" --query id -o tsv)
    az ad app delete --id "$AID" && log "Entra (lab tenant)" "app registration $APP ($AID) and its service principal" deleted
    az rest --method delete --url "https://graph.microsoft.com/v1.0/directory/deletedItems/$OBJ" && log "Entra (lab tenant)" "app $APP (object $OBJ) from deleted items" purged
    az group delete -n "$RG" --yes && log "lab subscription" "group $RG with everything in it" deleted
    az keyvault purge -n "$KV" -l eastus && log "lab subscription" "soft-deleted Key Vault $KV (held the QA1 key)" purged
    echo "read back: group exists $(az group exists -n "$RG"); app $(az ad app list --filter "appId eq '$AID'" --query 'length(@)' -o tsv); deleted item $(az rest --method get --url "https://graph.microsoft.com/v1.0/directory/deletedItems/$OBJ" -o tsv --query id 2>/dev/null || echo gone); vault in deleted list $(az keyvault list-deleted --query "[?name=='$KV'] | length(@)" -o tsv)"
    ;;
esac
