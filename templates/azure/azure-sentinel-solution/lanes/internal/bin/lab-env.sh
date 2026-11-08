# Lab only. Source this: puts the Logs Ingestion credentials and the DCR target into the environment. Never echoes the secret.
export AZ_TENANT_ID=$(az account show --query tenantId -o tsv)
export AZ_CLIENT_ID=a10c8499-b4ec-4a78-b683-6336c3ff572a
export AZ_CLIENT_SECRET=$(az keyvault secret show --vault-name abssentv20425 -n abstract-sentinel-client-secret --query value -o tsv)
export DCE_URL=$(az monitor data-collection endpoint show -g abstract-sentinel-lanes-lab -n abstract-dce --query logsIngestion.endpoint -o tsv)
export DCR_ID=$(az monitor data-collection rule show -g abstract-sentinel-lanes-lab -n abstract-dcr --query immutableId -o tsv)
export WS=$(az monitor log-analytics workspace show -g abstract-sentinel-lanes-lab -n abstract-sentinel-lanes-ws --query customerId -o tsv)
