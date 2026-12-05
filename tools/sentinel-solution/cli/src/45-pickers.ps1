# =====================================================================================================================
# Pick lists of what exists in Azure, each with Create new, and View, Update, Delete for the item picked. Resources are
# listed with Azure Resource Graph through its REST API (one call per list, the same token both engines use); tenants,
# subscriptions and regions through Azure Resource Manager; app registrations and service principals through Microsoft
# Graph. Every list can be filtered, and Delete shows what depends on the item before it asks.
# =====================================================================================================================
$script:Kinds = [ordered]@{
    tenant = @{ Label = 'Tenant'; Source = 'tenants'; CreateNote = 'A tenant is created in the Microsoft Entra admin center (Manage tenants), not from here.' }
    subscription = @{ Label = 'Subscription'; Source = 'subscriptions'; CreateNote = 'A subscription is created in the Azure portal (Subscriptions, Add) or by your billing administrator, not from here.' }
    'resource-group' = @{ Label = 'Resource group'; Type = 'microsoft.resources/subscriptions/resourcegroups'; Table = 'resourcecontainers'; Item = 'resource-group'; RegionType = 'Microsoft.Resources/resourceGroups' }
    workspace = @{ Label = 'Log Analytics workspace'; Type = 'microsoft.operationalinsights/workspaces'; Item = 'workspace'; RegionType = 'Microsoft.OperationalInsights/workspaces'; Update = 'retention' }
    sentinel = @{ Label = 'Microsoft Sentinel on a workspace'; Type = 'microsoft.operationsmanagement/solutions'; Where = "name startswith 'SecurityInsights('"; Item = 'sentinel' }
    dce = @{ Label = 'Data Collection Endpoint'; Type = 'microsoft.insights/datacollectionendpoints'; Item = 'intake'; RegionType = 'workspace'; Update = 'intake' }
    dcr = @{ Label = 'Data Collection Rule'; Type = 'microsoft.insights/datacollectionrules'; Item = 'intake'; RegionType = 'workspace'; Update = 'intake' }
    keyvault = @{ Label = 'Key Vault'; Type = 'microsoft.keyvault/vaults'; Item = 'keyvault'; RegionType = 'Microsoft.KeyVault/vaults' }
    app = @{ Label = 'App registration'; Source = 'graph-apps'; Item = 'app'; Update = 'app' }
    'service-principal' = @{ Label = 'Service principal'; Source = 'graph-sps'; Item = 'app' }
    'managed-identity' = @{ Label = 'Managed identity'; Type = 'microsoft.managedidentity/userassignedidentities'; Item = 'managed-identity'; RegionType = 'Microsoft.ManagedIdentity/userAssignedIdentities' }
    'logic-app' = @{ Label = 'Logic App (playbook)'; Type = 'microsoft.logic/workflows'; Item = 'playbooks'; Update = 'playbooks' }
    'api-connection' = @{ Label = 'API connection'; Type = 'microsoft.web/connections'; Item = 'playbooks'; Update = 'playbooks' }
    'event-hub' = @{ Label = 'Event Hubs namespace'; Type = 'microsoft.eventhub/namespaces'; Item = 'event-hub'; RegionType = 'Microsoft.EventHub/namespaces' }
}

function Invoke-AbsGraphQuery {
    # Azure Resource Graph over REST: rows as objects. The subscription of this session unless -All.
    [CmdletBinding()]
    param([string]$Query, [switch]$All)
    $body = @{ query = $Query; options = @{ resultFormat = 'objectArray'; '$top' = 1000 } }
    if (-not $All -and $script:S.Account) { $body.subscriptions = @($script:S.Account.SubscriptionId) }
    $r = Invoke-AbsRest -Method POST -Path '/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01' -Body $body
    if ($r.Status -ne 200) { throw "Azure Resource Graph refused the query ($($r.Status)): $($r.Text)" }
    Write-AbsTrace 'debug' "resource graph: $(@($r.Json.data).Count) rows for $Query"
    return , @($r.Json.data)
}
function Get-AbsKindQuery {
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Kind, [string]$ResourceGroup = '')
    $k = $script:Kinds[$Kind]
    $table = if ($k['Table']) { $k['Table'] } else { 'resources' }
    $q = "$table | where type =~ '$($k['Type'])'"
    if ($k['Where']) { $q += " and $($k['Where'])" }
    if ($ResourceGroup -and $Kind -ne 'resource-group') { $q += " and resourceGroup =~ '$($ResourceGroup.Replace("'", ''))'" }
    $q += ' | project name, id, location, resourceGroup, tags | order by name asc'
    return $q
}
function Get-AbsKindList {
    # What exists of a kind: objects with name, id, location, resourceGroup and a label for the pick list.
    [CmdletBinding()]
    param([string]$Kind, [string]$ResourceGroup = '')
    $k = $script:Kinds[$Kind]
    switch ($k['Source']) {
        'tenants' {
            $r = Get-AbsArm '/tenants?api-version=2022-12-01'
            return , @(@(Get-AbsList $r) | ForEach-Object { [pscustomobject]@{ name = $(if ($_.PSObject.Properties['displayName']) { $_.displayName } else { $_.tenantId }); id = $_.tenantId; location = ''; resourceGroup = ''; label = "$(if ($_.PSObject.Properties['displayName']) { $_.displayName } else { '' }) ($($_.tenantId))" } })
        }
        'subscriptions' {
            return , @(Get-AbsSubscriptionList | ForEach-Object { [pscustomobject]@{ name = $_.Name; id = $_.Id; location = ''; resourceGroup = ''; label = "$($_.Name) ($($_.Id))" } })
        }
        'graph-apps' {
            $r = Invoke-AbsRest -Method GET -Path '/v1.0/applications?$top=100&$select=id,appId,displayName,tags' -Resource graph
            return , @(@(Get-AbsList $r.Json) | ForEach-Object { [pscustomobject]@{ name = $_.displayName; id = $_.appId; location = ''; resourceGroup = ''; objectId = $_.id; tags = $_.tags; label = "$($_.displayName) (app $($_.appId))" } })
        }
        'graph-sps' {
            $r = Invoke-AbsRest -Method GET -Path "/v1.0/servicePrincipals?`$top=100&`$filter=servicePrincipalType eq 'Application'&`$select=id,appId,displayName,tags" -Resource graph
            return , @(@(Get-AbsList $r.Json) | ForEach-Object { [pscustomobject]@{ name = $_.displayName; id = $_.id; location = ''; resourceGroup = ''; appId = $_.appId; tags = $_.tags; label = "$($_.displayName) (object $($_.id))" } })
        }
    }
    $rows = Invoke-AbsGraphQuery (Get-AbsKindQuery -Kind $Kind -ResourceGroup $ResourceGroup)
    return , @($rows | ForEach-Object {
            $where = @($_.resourceGroup, $_.location | Where-Object { $_ }) -join ', '
            [pscustomobject]@{ name = $_.name; id = $_.id; location = $_.location; resourceGroup = $_.resourceGroup; tags = $_.tags; label = $(if ($where) { "$($_.name)  ($where)" } else { $_.name }) } })
}

function Get-AbsRegionList {
    # The regions a resource type can be created in, from its resource provider; a Data Collection Endpoint or Rule can
    # only go in the workspace's region.
    [CmdletBinding()]
    param([string]$ResourceType)
    $sub = $script:S.Account.SubscriptionId
    $all = Get-AbsArm "/subscriptions/$sub/locations?api-version=2022-12-01"
    $names = @{}
    foreach ($l in @(Get-AbsList $all)) { if ($l.metadata.regionType -eq 'Physical') { $names[$l.displayName] = $l.name } }
    if ($ResourceType -eq 'workspace') {
        $r = Get-AbsWorkspaceRegion
        if ($r) { return , @($r) }
        return , @($script:S.Settings.location)
    }
    if (-not $ResourceType -or $ResourceType -eq 'Microsoft.Resources/resourceGroups') { return , @($names.Values | Sort-Object) }
    $ns, $type = $ResourceType -split '/', 2
    $p = Get-AbsArm "/subscriptions/$sub/providers/$ns`?api-version=2021-04-01"
    $rt = @($p.resourceTypes) | Where-Object { $_.resourceType -eq $type } | Select-Object -First 1
    if (-not $rt) { return , @($names.Values | Sort-Object) }
    return , @(@($rt.locations) | ForEach-Object { if ($names.ContainsKey($_)) { $names[$_] } else { ($_ -replace '\s', '').ToLowerInvariant() } } | Sort-Object -Unique)
}
function Select-AbsRegion {
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$ResourceType, [string]$Default = '')
    $list = @(Invoke-AbsBusy 'Reading the regions this resource can use' { Get-AbsRegionList -ResourceType $ResourceType })
    if ($list.Count -eq 1) { Write-AbsInfo "Region: $($list[0]) (the one region this resource can use here)."; return $list[0] }
    $d = [Math]::Max(1, [array]::IndexOf($list, $(if ($Default) { $Default } else { $script:S.Settings.location })) + 1)
    $pick = Show-AbsScreen -Title 'Region' -Help "The list holds the regions where $ResourceType can be created. Type /text to filter, for example /east." -Choices @($list | ForEach-Object { [pscustomobject]@{ value = $_; label = $_ } }) -Default $d
    if ($pick -eq '__back__') { return '' }
    return $pick
}

function Get-AbsDependents {
    # What refers to a resource: resources whose properties name its id, role assignments on it, and for a resource group
    # or a workspace what is inside or points at it.
    [CmdletBinding()]
    param([string]$Kind, [object]$Resource)
    $out = [System.Collections.Generic.List[object]]::new()
    if ($Kind -in 'tenant', 'subscription', 'app', 'service-principal') { return , @() }
    $id = ([string]$Resource.id).ToLowerInvariant().Replace("'", '')
    if ($Kind -eq 'resource-group') {
        foreach ($x in (Invoke-AbsGraphQuery "resources | where resourceGroup =~ '$($Resource.name.Replace("'", ''))' | project name, type | order by type asc")) { $out.Add([pscustomobject]@{ name = $x.name; type = $x.type; why = 'inside the group' }) }
        return , @($out)
    }
    foreach ($x in (Invoke-AbsGraphQuery "resources | where tolower(tostring(properties)) contains '$id' and tolower(id) != '$id' | project name, type, resourceGroup | take 50")) { $out.Add([pscustomobject]@{ name = $x.name; type = $x.type; why = 'refers to it' }) }
    foreach ($x in (Invoke-AbsGraphQuery "authorizationresources | where type =~ 'microsoft.authorization/roleassignments' and tolower(tostring(properties.scope)) == '$id' | project name, type | take 50")) { $out.Add([pscustomobject]@{ name = $x.name; type = $x.type; why = 'role assignment on it' }) }
    if ($Kind -eq 'workspace') {
        foreach ($x in (Invoke-AbsGraphQuery "resources | where id startswith '$id/' | project name, type | take 50")) { $out.Add([pscustomobject]@{ name = $x.name; type = $x.type; why = 'inside the workspace' }) }
    }
    return , @($out)
}

function Show-AbsResourceView {
    [CmdletBinding()]
    param([string]$Kind, [object]$Resource)
    $k = $script:Kinds[$Kind]
    $rows = [ordered]@{ Kind = $k.Label; Name = $Resource.name; Id = $Resource.id }
    if ($Resource.resourceGroup) { $rows['Resource group'] = $Resource.resourceGroup }
    if ($Resource.location) { $rows['Region'] = $Resource.location }
    $tagged = [bool]($Resource.PSObject.Properties['tags'] -and $Resource.tags -and $Resource.tags.PSObject.Properties[$script:TagKey])
    $rows['Made by this tool'] = $(if ($tagged) { 'yes' } else { 'no' })
    if ($Kind -notin 'tenant', 'subscription', 'app', 'service-principal' -and $Resource.id -match '^/subscriptions/') {
        $full = Get-AbsArm "$($Resource.id)?api-version=$(Get-AbsApiVersion (Get-AbsResourceType $Resource.id))"
        if ($full -and $full.PSObject.Properties['properties'] -and $full.properties) {
            foreach ($p in @($full.properties.PSObject.Properties | Where-Object { $_.Value -is [string] -or $_.Value -is [int] -or $_.Value -is [long] -or $_.Value -is [bool] } | Select-Object -First 8)) { $rows[$p.Name] = [string]$p.Value }
        }
    }
    Write-AbsPanel -Title "$($k.Label): $($Resource.name)" -Rows $rows
}
function Remove-AbsPickedResource {
    # Delete from a pick list: what depends on it first, then the name typed back, then the same confirmation as every change.
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Kind, [object]$Resource)
    $k = $script:Kinds[$Kind]
    if ($Kind -in 'tenant', 'subscription') { Write-AbsCheck "A $($k.Label.ToLowerInvariant()) is not deleted from here."; return $false }
    $deps = @(Invoke-AbsBusy "Looking for what depends on $($Resource.name)" { Get-AbsDependents -Kind $Kind -Resource $Resource })
    Write-AbsHeading "Delete $($k.Label.ToLowerInvariant()) $($Resource.name)"
    if ($deps.Count) {
        Write-AbsCheck "$($deps.Count) item(s) depend on it, and stop working or go with it:"
        Write-AbsTable -Rows @($deps | Select-Object -First 25) -Columns 'name', 'type', 'why'
    } else { Write-AbsOk 'Nothing found that depends on it.' }
    $tagged = [bool]($Resource.PSObject.Properties['tags'] -and $Resource.tags -and $Resource.tags.PSObject.Properties[$script:TagKey])
    if (-not $tagged) { Write-AbsCheck 'This tool did not make it.' }
    if ($script:S.NonInteractive -or $script:S.WhatIf) { return (Confirm-AbsChange "delete $($k.Label) $($Resource.name)") }
    $typed = Read-AbsValue "Type its name ($($Resource.name)) to delete it, or press Enter to keep it" ''
    if ($typed -ne $Resource.name) { Write-AbsInfo 'Kept: the name did not match.'; return $false }
    if (-not (Confirm-AbsChange "delete $($k.Label) $($Resource.name)")) { return $false }
    if ($k['Item'] -and $script:RestHandlers.ContainsKey($k['Item']) -and $Kind -notin 'service-principal') {
        # The tool's own remove keeps its guards (it removes a group it made, never yours).
        return [bool](Invoke-AbsWithSettings -Kind $Kind -Resource $Resource -Script { & $script:RestHandlers[$k['Item']][2] })
    }
    if (-not $PSCmdlet.ShouldProcess($Resource.id, 'delete')) { return $false }
    # A service principal is a Microsoft Graph object (its id is a bare object id), never an ARM resource.
    $r = if ($Kind -eq 'service-principal') { Invoke-AbsRest -Method DELETE -Path "/v1.0/servicePrincipals/$($Resource.id)" -Resource graph }
    else { Invoke-AbsRest -Method DELETE -Path "$($Resource.id)?api-version=$(Get-AbsApiVersion (Get-AbsResourceType $Resource.id))" -Wait }
    if ($r.Status -in 200, 202, 204) { Add-AbsRemoved $Kind $Resource.id; Write-AbsOk "Deleted $($Resource.name)"; Add-AbsStep 'browse' $Kind 'delete' 'changed' $Resource.id; return $true }
    Write-AbsFail "Azure refused the delete ($($r.Status)): $($r.Text)"; Add-AbsStep 'browse' $Kind 'delete' 'failed' $r.Text
    return $false
}
function Invoke-AbsWithSettings {
    # Run a handler of this tool against the picked resource: the settings point at it for the call.
    [CmdletBinding()]
    param([string]$Kind, [object]$Resource, [scriptblock]$Script)
    # The settings are put back afterwards, so a deleted resource is not left in them (nor saved).
    $snapshot = $script:S.Settings | ConvertTo-Json -Depth 20 -Compress
    $s = $script:S.Settings
    switch ($Kind) {
        'resource-group' { $s.resourceGroup = $Resource.name }
        'workspace' { $s.resourceGroup = $Resource.resourceGroup; $s.workspace.name = $Resource.name }
        'keyvault' { $s.resourceGroup = $Resource.resourceGroup; $s.keyVault.name = $Resource.name }
        'managed-identity' { $s.resourceGroup = $Resource.resourceGroup; $s.identity.managedIdentityName = $Resource.name }
        'app' { $s.identity.clientId = $Resource.id }
        'sentinel' { $s.resourceGroup = $Resource.resourceGroup; $s.workspace.name = ($Resource.name -replace '^SecurityInsights\((.*)\)$', '$1') }
    }
    try { return (& $Script) }
    finally { $script:S.Settings = ConvertTo-AbsOrdered ($snapshot | ConvertFrom-Json -Depth 20) }
}
function Use-AbsPickedResource {
    # "Use this": the settings now name the picked resource.
    [CmdletBinding()]
    param([string]$Kind, [object]$Resource)
    $s = $script:S.Settings
    switch ($Kind) {
        'tenant' { Write-AbsInfo "Sign in to that tenant: az login --tenant $($Resource.id) (or Connect-AzAccount -Tenant $($Resource.id)), then start this tool again." }
        'subscription' { Set-AbsSubscription $Resource.id; $s.subscriptionId = $Resource.id }
        'resource-group' { $s.resourceGroup = $Resource.name; if ($Resource.location) { $s.location = $Resource.location } }
        'workspace' { $s.resourceGroup = $Resource.resourceGroup; $s.workspace.name = $Resource.name; $s.workspace.create = $false; if ($Resource.location) { $s.location = $Resource.location } }
        'sentinel' { $s.resourceGroup = $Resource.resourceGroup; $s.workspace.name = ($Resource.name -replace '^SecurityInsights\((.*)\)$', '$1') }
        'dce' { $s.intake.dataCollectionEndpointName = $Resource.name }
        'dcr' { $s.intake.dataCollectionRuleName = $Resource.name }
        'keyvault' { $s.keyVault.name = $Resource.name }
        'app' { $s.identity.clientId = $Resource.id; $s.identity.appName = $Resource.name }
        'service-principal' { $s.identity.objectId = $Resource.id; if ($Resource.appId) { $s.identity.clientId = $Resource.appId } }
        'managed-identity' { $s.identity.managedIdentityName = $Resource.name }
        default { Write-AbsInfo "$($script:Kinds[$Kind].Label) is not a setting of this tool; it is listed so you can view, update or delete it." ; return }
    }
    Write-AbsOk "Settings now use $($script:Kinds[$Kind].Label.ToLowerInvariant()) $($Resource.name). Save them with W."
}
function New-AbsPickedResource {
    # Create new from a pick list: the tool's own install for that item, or a plain Azure create.
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Kind)
    $k = $script:Kinds[$Kind]
    if ($k['CreateNote']) { Write-AbsInfo $k['CreateNote']; return $null }
    $s = $script:S.Settings
    switch ($Kind) {
        'resource-group' {
            $name = Read-AbsValue 'Name of the new resource group' 'abstract-sentinel' '^[-\w\._\(\)]{1,90}$' 'Use up to 90 letters, digits, - _ . ( )'
            $loc = Select-AbsRegion -ResourceType 'Microsoft.Resources/resourceGroups'
            if (-not $loc) { Write-AbsInfo 'Back: nothing created, the settings are unchanged.'; return $null }
            $s.resourceGroup = $name; $s.location = $loc
        }
        'workspace' {
            $name = Read-AbsValue 'Name of the new workspace' 'abstract-sentinel-ws' '^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$' 'Use 4 to 63 letters, digits and hyphens.'
            $loc = Select-AbsRegion -ResourceType 'Microsoft.OperationalInsights/workspaces'
            if (-not $loc) { Write-AbsInfo 'Back: nothing created, the settings are unchanged.'; return $null }
            $s.workspace.name = $name; $s.location = $loc; $s.workspace.create = $true
        }
        'keyvault' { $s.keyVault.name = Read-AbsValue 'Name of the new Key Vault' ("abskv-" + ([guid]::NewGuid().ToString('n').Substring(0, 8))) '^[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]$' 'Use 3 to 24 letters, digits and hyphens, starting with a letter.' }
        'managed-identity' { $s.identity.managedIdentityName = Read-AbsValue 'Name of the new managed identity' 'abstract-sentinel-identity' '^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$' 'Use 3 to 128 letters, digits, - and _.' }
        'app' { $s.identity.appName = Read-AbsValue 'Name of the new app registration' 'Abstract-Sentinel-App' '^[^"\\]{1,120}$' 'Up to 120 characters, no quotes.'; $s.identity.clientId = '' }
        'event-hub' {
            $name = Read-AbsValue 'Name of the new Event Hubs namespace' ("abs-eh-" + ([guid]::NewGuid().ToString('n').Substring(0, 8))) '^[A-Za-z][A-Za-z0-9-]{4,48}[A-Za-z0-9]$' 'Use 6 to 50 letters, digits and hyphens, starting with a letter.'
            $loc = Select-AbsRegion -ResourceType 'Microsoft.EventHub/namespaces'
            if (-not $loc) { Write-AbsInfo 'Back: nothing created.'; return $null }
            if (-not (Initialize-AbsResourceGroup)) { return $null }
            $id = "$(Get-AbsRgPath)/providers/Microsoft.EventHub/namespaces/$name"
            Show-AbsPlan @("Create Event Hubs namespace $name (Standard, 1 throughput unit) in $loc")
            if (-not (Confirm-AbsChange "create Event Hubs namespace $name")) { return $null }
            if (-not $PSCmdlet.ShouldProcess($id, 'create')) { return $null }
            $r = Invoke-AbsBusy "Creating Event Hubs namespace $name" { Invoke-AbsRest -Method PUT -Path "$id`?api-version=2024-01-01" -Body @{ location = $loc; sku = @{ name = 'Standard'; tier = 'Standard'; capacity = 1 }; tags = @{ $script:TagKey = $script:TagValue } } -Wait }
            if ($r.Status -lt 300) { Add-AbsCreated 'event-hub' $id $name; Add-AbsStep 'browse' 'event-hub' 'install' 'changed' $id; Write-AbsOk "Created $name"; return $true }
            Write-AbsFail "Azure refused it ($($r.Status)): $($r.Text)"; Add-AbsStep 'browse' 'event-hub' 'install' 'failed' $r.Text; return $false
        }
    }
    $item = Get-AbsItem -Id $k['Item']
    return (Invoke-AbsItem -Item $item -Action 'install')
}
function Update-AbsPickedResource {
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Kind, [object]$Resource)
    $k = $script:Kinds[$Kind]
    switch ($k['Update']) {
        'retention' {
            $days = Read-AbsValue "Interactive retention of $($Resource.name), in days (30 to 730)" '90' '^([3-9][0-9]|[1-6][0-9]{2}|7[0-2][0-9]|730)$' 'A number from 30 to 730.'
            if (-not (Confirm-AbsChange "set retention of $($Resource.name) to $days days")) { return $false }
            if (-not $PSCmdlet.ShouldProcess($Resource.id, 'update retention')) { return $false }
            $r = Invoke-AbsRest -Method PATCH -Path "$($Resource.id)?api-version=2023-09-01" -Body @{ properties = @{ retentionInDays = [int]$days } }
            if ($r.Status -lt 300) { Write-AbsOk "Retention of $($Resource.name) is $days days"; Add-AbsStep 'browse' 'workspace' 'update' 'changed' "retention $days"; return $true }
            Write-AbsFail "Azure refused it ($($r.Status)): $($r.Text)"; return $false
        }
        { $_ -in 'intake', 'playbooks' } { Use-AbsPickedResource -Kind $Kind -Resource $Resource; return (Invoke-AbsItems -Items @(Get-AbsSectionItems $_ @{} $(if ($_ -eq 'intake') { 'intake' } else { '' }) | Where-Object kind -NE 'action') -Action 'update') }
        'app' { Use-AbsPickedResource -Kind $Kind -Resource $Resource; return (Invoke-AbsItem -Item (Get-AbsItem -Id 'app') -Action 'install') }
        default { Write-AbsInfo "Nothing of a $($k.Label.ToLowerInvariant()) is changed from here: Settings sets what the next install uses."; return $true }
    }
}

function Select-AbsResource {
    # The pick list for one kind: what exists, Create new, and for the picked item Use this, View, Update and Delete.
    # Returns the resource picked with Use this, or $null.
    [CmdletBinding()]
    param([string]$Kind, [string]$ResourceGroup = '', [switch]$Choose)
    $k = $script:Kinds[$Kind]
    Enter-AbsScreen $k.Label
    try {
        while ($true) {
            $listArgs = @{ Kind = $Kind; ResourceGroup = $ResourceGroup }
            $list = @(Invoke-AbsBusy "Listing $($k.Label.ToLowerInvariant())s" { Get-AbsKindList @listArgs })
            $choices = @([pscustomobject]@{ value = '__new__'; label = '+ Create new'; key = 'N' })
            $choices += @(for ($i = 0; $i -lt $list.Count; $i++) { [pscustomobject]@{ value = "$i"; label = $list[$i].label } })
            $help = "Pick an existing $($k.Label.ToLowerInvariant()) to view, use, update or delete it, or N to create a new one. Type /text to filter the list."
            $pick = Show-AbsScreen -Title "$($k.Label): $($list.Count) found" -Choices $choices -Help $help -Default $(if ($list.Count) { 2 } else { 1 })
            if ($pick -eq '__back__') { return $null }
            if ($pick -eq '__new__') { [void](New-AbsPickedResource -Kind $Kind); continue }
            $res = $list[[int]$pick]
            $r = Show-AbsResourceActions -Kind $Kind -Resource $res -Choose:$Choose
            if ($r -eq 'used' -and $Choose) { return $res }
        }
    } finally { Exit-AbsScreen }
}
function Show-AbsResourceActions {
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Kind, [object]$Resource, [switch]$Choose)
    Enter-AbsScreen $Resource.name
    try {
        while ($true) {
            $acts = @(
                [pscustomobject]@{ value = 'use'; label = $(if ($Choose) { 'Use this one' } else { 'Use this in the settings' }); key = 'U' }
                [pscustomobject]@{ value = 'view'; label = 'View'; key = 'V' }
                [pscustomobject]@{ value = 'update'; label = 'Update or modify'; key = 'E' }
                [pscustomobject]@{ value = 'delete'; label = 'Delete (shows what depends on it, then asks)'; key = 'D' })
            $a = Show-AbsScreen -Title "$($script:Kinds[$Kind].Label): $($Resource.name)" -Choices $acts -Help 'U uses it in the settings, V shows it, E updates it, D deletes it after showing what depends on it.' -Default 1
            switch ($a) {
                '__back__' { return 'back' }
                'use' { Use-AbsPickedResource -Kind $Kind -Resource $Resource; return 'used' }
                'view' { Show-AbsResourceView -Kind $Kind -Resource $Resource }
                'update' { try { [void](Update-AbsPickedResource -Kind $Kind -Resource $Resource) } catch { if (Test-AbsNav $_) { throw }; Write-AbsFail $_.Exception.Message } }
                'delete' { try { if (Remove-AbsPickedResource -Kind $Kind -Resource $Resource) { return 'deleted' } } catch { if (Test-AbsNav $_) { throw }; Write-AbsFail $_.Exception.Message } }
            }
        }
    } finally { Exit-AbsScreen }
}
function Show-AbsTree {
    # The resource group as a tree: what this tool reads and installs, grouped by type.
    [CmdletBinding()]
    param([string]$ResourceGroup)
    $rows = @(Invoke-AbsBusy "Reading $ResourceGroup" { Invoke-AbsGraphQuery "resources | where resourceGroup =~ '$($ResourceGroup.Replace("'", ''))' | project name, type, location | order by type asc, name asc" })
    $tree = [ordered]@{}
    foreach ($r in $rows) { $t = ($r.type -split '/', 2)[1]; if (-not $tree.Contains($t)) { $tree[$t] = [System.Collections.Generic.List[string]]::new() }; $tree[$t].Add($r.name) }
    Write-AbsTree -Root "$ResourceGroup ($($rows.Count) resources)" -Tree $tree
}
