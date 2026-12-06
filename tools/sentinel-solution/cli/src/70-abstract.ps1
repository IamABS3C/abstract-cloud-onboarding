
# =====================================================================================================================
# 8. Abstract: the API key goes to Key Vault only; the Microsoft Sentinel destination is created, checked and deleted
# through the Abstract API. Endpoints (merged spec, live+documented): GET /v2/integrations/versions/, GET and POST
# /v2/configurations/, PATCH /v2/configurations/{id}, GET /v2/configurations/{id}, DELETE /v1/configurations/{id}
# (needs vendor_account_id in the query), POST and GET /v1/api-keys/, DELETE /v1/api-keys/{key_id}.
# =====================================================================================================================
$script:DestinationKind = 'default.azure_sentinel_destination'

function Get-AbsApiKey {
    # The Abstract API key, as a SecureString: Key Vault, then this run's memory, then a local SecretManagement vault, then
    # ABSTRACT_API_KEY (read once and removed from the environment), then a hidden prompt.
    [CmdletBinding()]
    [OutputType([securestring])]
    param([switch]$NoVault)
    $name = $script:S.Settings.keyVault.apiKeySecretName
    if ($script:S.InMemory.ContainsKey('abstract-api-key')) { return $script:S.InMemory['abstract-api-key'] }
    if (-not $NoVault) { $k = Get-AbsVaultSecret $name; if ($k) { $script:S.InMemory['abstract-api-key'] = $k; return $k } }
    if (Get-Command Get-Secret -ErrorAction SilentlyContinue) {
        try { $k = Get-Secret -Name 'abstract-sentinel-api-key' -ErrorAction Stop; if ($k -is [securestring]) { [void](ConvertFrom-AbsSecure $k); $script:S.InMemory['abstract-api-key'] = $k; return $k } } catch { Write-AbsLog 'no local secret abstract-sentinel-api-key' }
    }
    if ($env:ABSTRACT_API_KEY) {
        $k = ConvertTo-AbsSecure $env:ABSTRACT_API_KEY
        Remove-Item Env:ABSTRACT_API_KEY -ErrorAction SilentlyContinue
        $script:S.InMemory['abstract-api-key'] = $k
        return $k
    }
    $k = Read-AbsSecret 'Abstract API key'
    if ($k -and $k.Length) { $script:S.InMemory['abstract-api-key'] = $k; return $k }
    throw 'No Abstract API key: store one in Key Vault (8. Abstract, Abstract API key), or set ABSTRACT_API_KEY for this run.'
}
function Invoke-AbsAbstract {
    [CmdletBinding()]
    param([string]$Method = 'GET', [string]$Path, [hashtable]$Form = $null, [object]$Json = $null, [securestring]$ApiKey = $null)
    $s = $script:S.Settings.abstract
    if ($s.baseUrl -notmatch '^https://') { throw "abstract.baseUrl must be https:// (the API key is sent with every call): $($s.baseUrl)" }
    if (-not $s.vendorAccountId) { throw 'No Abstract vendor account ID in the settings (abstract.vendorAccountId).' }
    $key = if ($ApiKey) { $ApiKey } else { Get-AbsApiKey }
    $h = @{ Authorization = 'Bearer ' + (ConvertFrom-AbsSecure $key); 'X-AS-Vendor-Account-ID' = $s.vendorAccountId; Accept = 'application/json' }
    $uri = $s.baseUrl.TrimEnd('/') + $Path
    Write-AbsLog "abstract $Method $uri"
    $r = if ($Form) { Invoke-AbsHttp -Method $Method -Uri $uri -Headers $h -Form $Form } elseif ($null -ne $Json) { Invoke-AbsHttp -Method $Method -Uri $uri -Headers $h -Body ($Json | ConvertTo-Json -Depth 20 -Compress) } else { Invoke-AbsHttp -Method $Method -Uri $uri -Headers $h -Body $null }
    $j = $null
    if ($r.Text) { try { $j = $r.Text | ConvertFrom-Json -Depth 50 } catch { $j = $null } }
    if ($r.Status -ge 300) { Write-AbsLog ("abstract {0} {1} -> {2} {3}" -f $Method, $Path, $r.Status, $r.Text) }
    return [pscustomobject]@{ Status = $r.Status; Json = $j; Text = $r.Text }
}

# ---------------------------------------------------------------------------------------------------------------------
# The API key in Key Vault
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsKeyStatus {
    if (-not $script:S.Settings.keyVault.name) { return [pscustomobject]@{ State = 'not installed'; Detail = 'no Key Vault in the settings' } }
    $m = Get-AbsArm "$(Get-AbsVaultPath)/secrets/$($script:S.Settings.keyVault.apiKeySecretName)?api-version=2023-07-01"
    if (-not $m) { return [pscustomobject]@{ State = 'not installed'; Detail = "no secret $($script:S.Settings.keyVault.apiKeySecretName) in $($script:S.Settings.keyVault.name)" } }
    return [pscustomobject]@{ State = 'installed'; Detail = "secret $($m.name) in $($script:S.Settings.keyVault.name), updated $($m.properties.attributes.updated)" }
}
function Install-AbsKey {
    [CmdletBinding()]
    param([securestring]$Key = $null)
    Connect-AbsAzure | Out-Null
    if (-not $script:S.Settings.keyVault.name -or -not (Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01")) { Write-AbsFail 'Install the Key Vault before this (7. Playbooks, Key Vault).'; Add-AbsStep 'abstract' 'abstract-key' 'install' 'failed' 'no Key Vault'; return $false }
    $k = if ($Key) { $Key } else { Get-AbsApiKey -NoVault }
    $name = $script:S.Settings.keyVault.apiKeySecretName
    Show-AbsPlan @("Store  the Abstract API key in Key Vault $($script:S.Settings.keyVault.name) as secret $name (the value is never shown or written to a file)")
    if (-not (Confirm-AbsChange "store the Abstract API key in Key Vault")) { Add-AbsStep 'abstract' 'abstract-key' 'install' 'skipped'; return $false }
    $uri = Set-AbsVaultSecret -Name $name -Value $k
    $script:S.InMemory['abstract-api-key'] = $k
    Add-AbsCreated 'keyVaultSecret' "$(Get-AbsVaultPath)/secrets/$name" 'Abstract API key'
    Add-AbsStep 'abstract' 'abstract-key' 'install' 'changed' "stored as $uri"
    Write-AbsOk "Stored the Abstract API key in Key Vault ($uri)"
    return $true
}
function Remove-AbsKey {
    [CmdletBinding()]
    param()
    $st = Get-AbsKeyStatus
    if ($st.State -ne 'installed') { Write-AbsOk 'No API key secret to remove.'; return $true }
    $name = $script:S.Settings.keyVault.apiKeySecretName
    Show-AbsPlan @("Delete  secret $name from Key Vault $($script:S.Settings.keyVault.name) (the key itself stays valid in Abstract)")
    if (-not (Confirm-AbsChange "delete the secret $name")) { return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsVaultPath)/secrets/$name`?api-version=2023-07-01"
    if ($r.Status -eq 405 -or $r.Status -eq 404) {
        $r = Invoke-AbsRest -Method DELETE -Path "https://$($script:S.Settings.keyVault.name).vault.azure.net/secrets/$name`?api-version=7.4" -Resource vault
    }
    $ok = $r.Status -lt 300
    if ($ok) { Add-AbsRemoved 'keyVaultSecret' "$(Get-AbsVaultPath)/secrets/$name" }
    elseif ($r.Status -eq 403) { Write-AbsFail "Key Vault $($script:S.Settings.keyVault.name) refused to delete the secret $name (HTTP 403): that needs Key Vault Secrets Officer on the vault, which this tool never grants. The secret is still there; delete it with that role, or delete the vault." }
    else { Write-AbsFail "Key Vault did not delete the secret $name (HTTP $($r.Status)); it is still there." }
    Add-AbsStep 'abstract' 'abstract-key' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) "HTTP $($r.Status)"
    return $ok
}

# ---------------------------------------------------------------------------------------------------------------------
# A new API key made for this setup (and removed by id, never by name)
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsNewKeyStatus {
    $id = $script:S.Settings.abstract.createdKeyId
    if (-not $id) { return [pscustomobject]@{ State = 'not installed'; Detail = 'this tool has not made a key for this setup' } }
    $hit = Find-AbsApiKeyById $id
    if ($hit) { return [pscustomobject]@{ State = 'installed'; Detail = "key $($hit.name) ($($hit.nanoid)), expires $($hit.expiration_date)" } }
    return [pscustomobject]@{ State = 'not installed'; Detail = "key $id is no longer listed" }
}
function Find-AbsApiKeyById([string]$Id) {
    for ($page = 1; $page -le 50; $page++) {
        $r = Invoke-AbsAbstract GET "/v1/api-keys/?page_number=$page&page_size=100"
        if ($r.Status -ne 200) { return $null }
        $hit = @($r.Json.items) | Where-Object { $_.nanoid -eq $Id } | Select-Object -First 1
        if ($hit) { return $hit }
        if (@($r.Json.items).Count -lt 100) { return $null }
    }
    return $null
}
function Install-AbsNewKey {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $s = $script:S.Settings
    if (-not $s.keyVault.name -or -not (Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01")) { Write-AbsFail 'Install the Key Vault before this (7. Playbooks, Key Vault).'; Add-AbsStep 'abstract' 'abstract-key-new' 'install' 'failed' 'no Key Vault'; return $false }
    $current = Get-AbsApiKey
    $name = 'abstract-sentinel-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss') + '-' + ([guid]::NewGuid().ToString('n').Substring(0, 6))
    $days = [int]$s.abstract.apiKeyDays
    Show-AbsPlan @("Create  Abstract API key $name, valid $days day(s), on vendor account $($s.abstract.vendorAccountId)",
        "Store   it in Key Vault $($s.keyVault.name) as secret $($s.keyVault.apiKeySecretName); the value is never shown or written to a file")
    if (-not (Confirm-AbsChange "create the Abstract API key $name")) { Add-AbsStep 'abstract' 'abstract-key-new' 'install' 'skipped'; return $false }
    $r = Invoke-AbsAbstract POST '/v1/api-keys/' -Json @{ name = $name; days_to_expire = $days } -ApiKey $current
    if ($r.Status -ge 300 -or -not $r.Json.key_value) { Write-AbsFail "Abstract refused the new key (HTTP $($r.Status))."; Add-AbsStep 'abstract' 'abstract-key-new' 'install' 'failed' "HTTP $($r.Status)"; return $false }
    $newKey = ConvertTo-AbsSecure ([string]$r.Json.key_value)
    $intId = [string]$r.Json.key_id
    $r = $null
    $listed = $null
    for ($page = 1; $page -le 50 -and -not $listed; $page++) {
        $l = Invoke-AbsAbstract GET "/v1/api-keys/?page_number=$page&page_size=100" -ApiKey $current
        $listed = @($l.Json.items) | Where-Object { $_.name -eq $name } | Select-Object -First 1
        if (@($l.Json.items).Count -lt 100) { break }
    }
    $id = if ($listed) { [string]$listed.nanoid } else { $intId }
    $s.abstract.createdKeyId = $id
    Add-AbsCreated 'abstractApiKey' $id $name 'abstract'
    $uri = Set-AbsVaultSecret -Name $s.keyVault.apiKeySecretName -Value $newKey
    $script:S.InMemory['abstract-api-key'] = $newKey
    Add-AbsCreated 'keyVaultSecret' "$(Get-AbsVaultPath)/secrets/$($s.keyVault.apiKeySecretName)" 'Abstract API key (new)'
    $check = Invoke-AbsAbstract GET '/v2/auth/' -ApiKey $newKey
    Add-AbsStep 'abstract' 'abstract-key-new' 'install' $(if ($check.Status -eq 200) { 'changed' } else { 'warning' }) "key $name id $id; stored as $uri; GET /v2/auth/ with it: HTTP $($check.Status)"
    Write-AbsOk "Created Abstract API key $name (id $id), stored in Key Vault; it signs in: HTTP $($check.Status)"
    return $true
}
function Remove-AbsNewKey {
    [CmdletBinding()]
    param()
    $id = $script:S.Settings.abstract.createdKeyId
    if (-not $id) { Write-AbsOk 'This tool made no key for this setup; nothing to remove.'; return $true }
    $hit = Find-AbsApiKeyById $id
    if (-not $hit -or $hit.name -notlike 'abstract-sentinel-*') { Write-AbsCheck "Key $id is not listed, or is not one this tool made; nothing deleted."; Add-AbsStep 'abstract' 'abstract-key-new' 'remove' 'skipped' 'not found by id'; return $true }
    Show-AbsPlan @("Delete  Abstract API key $($hit.name) (id $id). Every other key is left alone.")
    if (-not (Confirm-AbsChange "delete the Abstract API key $($hit.name)")) { return $false }
    $r = Invoke-AbsAbstract DELETE "/v1/api-keys/$id"
    $ok = $r.Status -lt 300
    if ($ok) { Add-AbsRemoved 'abstractApiKey' $id 'abstract'; $script:S.Settings.abstract.createdKeyId = ''; $script:S.InMemory.Remove('abstract-api-key') }
    Add-AbsStep 'abstract' 'abstract-key-new' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) "HTTP $($r.Status)"
    return $ok
}

# ---------------------------------------------------------------------------------------------------------------------
# The Microsoft Sentinel destination
# ---------------------------------------------------------------------------------------------------------------------
function New-AbsClientSecret {
    # When this account cannot read the app's secret back from Key Vault (that needs Key Vault Secrets User, which this tool
    # never grants), a new client secret for an app this tool made is the way to hand one to Abstract: it is created, kept
    # in memory for this run, stored in Key Vault, and never shown.
    [CmdletBinding()]
    [OutputType([securestring])]
    param()
    $a = Get-AbsApp
    if (-not $a -or @($a.tags) -notcontains $script:TagValue) { return $null }
    Show-AbsPlan @("Create  a new client secret for app $($a.displayName) (valid 1 year) for the Abstract destination; never shown",
        "Store   it in Key Vault $($script:S.Settings.keyVault.name) as $($script:S.Settings.keyVault.clientSecretName)")
    if (-not (Confirm-AbsChange "add a client secret to the app $($a.displayName)")) { return $null }
    $pw = Invoke-AbsRest -Method POST -Path "/v1.0/applications/$($a.id)/addPassword" -Resource graph -Body @{ passwordCredential = @{ displayName = 'abstract-sentinel destination'; endDateTime = (Get-Date).ToUniversalTime().AddYears(1).ToString('o') } }
    if ($pw.Status -ge 300) { Write-AbsFail 'Microsoft Graph refused a new client secret.'; return $null }
    $sec = ConvertTo-AbsSecure ([string]$pw.Json.secretText)
    $pw = $null
    $script:S.InMemory[$script:S.Settings.keyVault.clientSecretName] = $sec
    if ($script:S.Settings.keyVault.name) { [void](Set-AbsVaultSecret -Name $script:S.Settings.keyVault.clientSecretName -Value $sec) }
    Add-AbsStep 'identity' 'app' 'secret' 'changed' "new client secret for $($a.appId), stored in Key Vault"
    Write-AbsOk 'Created a new client secret and stored it in Key Vault.'
    return $sec
}
function Get-AbsDestinationFields {
    # tenant, client id, endpoint, rule id and stream from Azure itself; never typed by hand.
    [CmdletBinding()]
    param([string]$Rule = '')
    $s = $script:S.Settings
    if (-not $Rule) { $Rule = $s.intake.dataCollectionRuleName }
    $dcr = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionRules/$Rule`?api-version=2023-03-11"
    if (-not $dcr) { throw "No Data Collection Rule $Rule in $($s.resourceGroup). Install Data collection before this (5. Data intake)." }
    $dce = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionEndpoints/$($s.intake.dataCollectionEndpointName)?api-version=2023-03-11"
    if (-not $dce) { throw "No Data Collection Endpoint $($s.intake.dataCollectionEndpointName) in $($s.resourceGroup)." }
    if (-not $s.identity.clientId) { throw 'No app client ID in the settings. Install the app before this (3. Identity).' }
    $stream = @($dcr.properties.streamDeclarations.PSObject.Properties.Name | Where-Object { $_ -like 'Custom-*' }) | Select-Object -First 1
    return [ordered]@{ tenant_id = $script:S.Account.TenantId; client_id = $s.identity.clientId; data_collection_endpoint = [string]$dce.properties.logsIngestion.endpoint
        data_collection_rule_id = [string]$dcr.properties.immutableId; log_stream_name = [string]$stream }
}
function Find-AbsDestination {
    # Every configuration with exactly this name, across every page.
    [CmdletBinding()]
    param([string]$Name)
    $hits = @()
    $enc = [uri]::EscapeDataString($Name)
    for ($page = 1; $page -le 100; $page++) {
        $r = Invoke-AbsAbstract GET "/v2/configurations/?name=$enc&page_number=$page&page_size=100"
        if ($r.Status -ne 200) { throw "Abstract would not list configurations (HTTP $($r.Status))." }
        $items = @($r.Json.items)
        $hits += @($items | Where-Object { $_.name -eq $Name })
        if (-not $items.Count -or ($r.Json.page_number * $r.Json.page_size) -ge $r.Json.total_count) { break }
    }
    return , $hits
}
function Get-AbsDestinationStatus {
    $s = $script:S.Settings.abstract
    if (-not $s.vendorAccountId) { return [pscustomobject]@{ State = 'unknown'; Detail = 'no Abstract vendor account ID in the settings' } }
    if ($s.destinationId) {
        $r = Invoke-AbsAbstract GET "/v2/configurations/$($s.destinationId)"
        if ($r.Status -eq 200) { return [pscustomobject]@{ State = 'installed'; Detail = "$($r.Json.name) ($($s.destinationId)), $(if ($r.Json.active) { 'on' } else { 'off' }), $($r.Json.integration_id)" } }
        return [pscustomobject]@{ State = 'not installed'; Detail = "destination $($s.destinationId) is gone (HTTP $($r.Status))" }
    }
    $hits = Find-AbsDestination $s.destinationName
    if ($hits.Count -eq 1) { return [pscustomobject]@{ State = 'installed'; Detail = "$($hits[0].name) ($($hits[0].nanoid)), made outside this tool" } }
    return [pscustomobject]@{ State = 'not installed'; Detail = "no destination named $($s.destinationName)" }
}
function Install-AbsDestination {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $s = $script:S.Settings
    $f = Get-AbsDestinationFields
    # The Abstract key first: without it nothing below can reach Abstract, and a client secret made before finding that
    # out would stay on the app unused (round 6, evidence 557).
    [void](Get-AbsApiKey)
    $secret = Get-AbsVaultSecret $s.keyVault.clientSecretName
    if (-not $secret) { $secret = New-AbsClientSecret }
    if (-not $secret) { $secret = Read-AbsSecret "Client secret of app $($s.identity.clientId)" }
    if (-not $secret -or -not $secret.Length) { throw 'No client secret for the app: install the app with this tool (it keeps the secret in Key Vault), or type it when asked.' }
    $v = Invoke-AbsAbstract GET "/v2/integrations/versions/?prefixes=$script:DestinationKind"
    $known = @(@($v.Json) | ForEach-Object { @($_.versions) } | ForEach-Object integration_id)
    if ($v.Status -eq 200 -and $s.abstract.integrationId -notin $known) { throw "Integration $($s.abstract.integrationId) is not offered on this instance. Offered: $($known -join ', ')" }
    $hits = Find-AbsDestination $s.abstract.destinationName
    if ($hits.Count -gt 1) { throw "$($hits.Count) configurations are named '$($s.abstract.destinationName)'; refusing to guess which to update." }
    $cur = if ($hits.Count) { $hits[0] } else { $null }
    if ($cur -and "$($cur.integration_id)" -notlike "$script:DestinationKind.*") { throw "Configuration $($cur.nanoid) is named '$($s.abstract.destinationName)' but is not an Azure Sentinel Destination; choose another destination name." }
    $plan = @("$(if ($cur) { "Update  destination $($cur.nanoid)" } else { 'Create  destination' }) '$($s.abstract.destinationName)' on $($s.abstract.baseUrl), vendor account $($s.abstract.vendorAccountId)",
        "        integration $($s.abstract.integrationId)$(if (-not $cur) { ", $(if ($s.abstract.active) { 'on' } else { 'off' })" })")
    foreach ($k in $f.Keys) { $plan += ('        {0,-26} {1}' -f $k, $f[$k]) }
    $plan += '        client_secret              (from Key Vault, hidden)'
    Show-AbsPlan $plan
    if (-not (Confirm-AbsChange "$(if ($cur) { 'update' } else { 'create' }) the Abstract destination")) { Add-AbsStep 'abstract' 'destination' 'install' 'skipped'; return $false }
    $params = [ordered]@{}
    foreach ($k in $f.Keys) { $params[$k] = $f[$k] }
    $params['client_secret'] = ConvertFrom-AbsSecure $secret
    $pjson = $params | ConvertTo-Json -Compress
    $params = $null
    if ($cur) {
        $r = Invoke-AbsAbstract PATCH "/v2/configurations/$($cur.nanoid)" -Form @{ parameters = $pjson; active = ([string][bool]$cur.active).ToLowerInvariant() }
        $id = $cur.nanoid
    } else {
        $r = Invoke-AbsAbstract POST '/v2/configurations/' -Form @{ name = $s.abstract.destinationName; integration_id = $s.abstract.integrationId; parameters = $pjson; active = ([string][bool]$s.abstract.active).ToLowerInvariant(); store_raw_event = 'false' }
        $id = if ($r.Json) { [string]$r.Json.nanoid } else { '' }
    }
    $pjson = $null
    if ($r.Status -ge 300 -or -not $id) { Write-AbsFail "Abstract refused the destination (HTTP $($r.Status)): $(Protect-AbsText $r.Text)"; Add-AbsStep 'abstract' 'destination' 'install' 'failed' "HTTP $($r.Status)"; return $false }
    if (-not $cur) { $s.abstract.destinationId = $id; Add-AbsCreated 'abstractDestination' $id $s.abstract.destinationName 'abstract' }
    $back = Invoke-AbsAbstract GET "/v2/configurations/$id"
    $bad = @($f.Keys | Where-Object { "$($back.Json.parameters.$_)" -ne "$($f[$_])" })
    if ($back.Status -ne 200 -or $bad) { Write-AbsFail "Read back did not match: $($bad -join ', ')"; Add-AbsStep 'abstract' 'destination' 'install' 'failed' "read-back mismatch $($bad -join ',')"; return $false }
    Add-AbsStep 'abstract' 'destination' 'install' 'changed' "$(if ($cur) { 'updated' } else { 'created' }) $id; read back: 5 of 5 fields match; client secret masked by the API"
    Write-AbsOk "$(if ($cur) { 'Updated' } else { 'Created' }) destination $id and read it back: tenant, client ID, endpoint, rule ID and stream match."
    return $true
}
function Remove-AbsDestination {
    [CmdletBinding()]
    param()
    $s = $script:S.Settings.abstract
    if (-not $s.destinationId) { Write-AbsCheck 'This tool removes a destination it made itself (abstract.destinationId in the settings), never another. Nothing deleted.'; Add-AbsStep 'abstract' 'destination' 'remove' 'skipped' 'not made by this tool'; return $true }
    $r = Invoke-AbsAbstract GET "/v2/configurations/$($s.destinationId)"
    if ($r.Status -ne 200) { Write-AbsOk "Destination $($s.destinationId) is already gone."; $s.destinationId = ''; return $true }
    if ($r.Json.name -ne $s.destinationName) { Write-AbsFail "Configuration $($s.destinationId) is named '$($r.Json.name)', not '$($s.destinationName)'; nothing deleted."; return $false }
    Show-AbsPlan @("Delete  Abstract destination '$($r.Json.name)' ($($s.destinationId)). Events already sent stay in Microsoft Sentinel.")
    if (-not (Confirm-AbsChange "delete the Abstract destination $($s.destinationId)")) { return $false }
    $d = Invoke-AbsAbstract DELETE "/v1/configurations/$($s.destinationId)?vendor_account_id=$([uri]::EscapeDataString($s.vendorAccountId))"
    $ok = $d.Status -lt 300
    if ($ok) { Add-AbsRemoved 'abstractDestination' $s.destinationId 'abstract'; $s.destinationId = '' }
    Add-AbsStep 'abstract' 'destination' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) "HTTP $($d.Status)"
    return $ok
}
