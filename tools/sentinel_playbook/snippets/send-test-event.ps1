# Send one test event through the Logs Ingestion API, as the Abstract app.
# Fill in the five values: the deployment's outputs and the Abstract app's registration.
$TenantId = "<tenant-id>"
$ClientId = "<abstract-app-client-id>"
$Dce      = "<dataCollectionEndpointUrl>"
$Dcr      = "<dataCollectionRuleImmutableId>"
$Stream   = "Custom-AbstractEventLogs_CL"
$Secret   = Read-Host "Abstract app secret" -AsSecureString

$Token = (Invoke-RestMethod -Method Post -Uri "https://login.microsoftonline.com/$TenantId/oauth2/v2.0/token" -Body @{
  grant_type = "client_credentials"; client_id = $ClientId; scope = "https://monitor.azure.com/.default"
  client_secret = [System.Net.NetworkCredential]::new("", $Secret).Password }).access_token

$Now  = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$Body = ConvertTo-Json -InputObject @(@{ timestamp = $Now; acs_type = "event"; vendor = "abstract"; product = "test"; message = "Abstract test event $Now" })
$Resp = Invoke-WebRequest -Method Post -Uri "$Dce/dataCollectionRules/$Dcr/streams/$($Stream)?api-version=2023-01-01" `
  -Headers @{ Authorization = "Bearer $Token" } -ContentType "application/json" -Body $Body
"HTTP $($Resp.StatusCode)"
