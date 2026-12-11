
# =====================================================================================================================
# 2. Settings: one JSON file with every choice and no secret. It can be exported as an ARM parameters file for the full
# template, and an ARM parameters file can be imported into it.
# =====================================================================================================================
function New-AbsSettings {
    [CmdletBinding()]
    [OutputType([hashtable])]
    param()
    return [ordered]@{
        schema = 'abstract-sentinel-settings/1'
        engine = 'cli'; subscriptionId = ''; resourceGroup = ''; location = 'eastus'
        workspace = [ordered]@{ name = ''; create = $false; retentionDays = 90 }
        identity = [ordered]@{ appName = 'Abstract-Sentinel-App'; clientId = ''; objectId = ''; createdByTool = $false; clientSecretKeyId = ''; replacedClientSecretKeyIds = @(); managedIdentityName = 'abstract-sentinel-identity' }
        keyVault = [ordered]@{ name = ''; apiKeySecretName = 'abstract-api-key'; clientSecretName = 'abstract-sentinel-client-secret' }
        intake = [ordered]@{ dataCollectionEndpointName = 'abstract-dce'; dataCollectionRuleName = 'abstract-dcr'; vendors = @(); families = @(); storeOnce = $true; fallbackTable = 'whenNeeded'; asim = @(); lakeTable = ''; lakeCategories = @(); contentHub = $false }
        content = [ordered]@{ choice = 'dataplane-content'; parts = @('connector', 'parsers', 'analytics-rules', 'hunting-queries', 'workbooks', 'automation-rules'); enableRules = $false }
        playbooks = [ordered]@{ install = $true; lookbackHours = 24; grantSentinelAutomationRole = $false }
        abstract = [ordered]@{ baseUrl = 'https://api.abstractsecurity.app'; vendorAccountId = ''; destinationName = ''; integrationId = 'default.azure_sentinel_destination.0_1_1'; active = $true; apiKeyDays = 90; destinationId = ''; familyDestinationIds = [ordered]@{}; adoptedDestinationIds = [ordered]@{}; createdKeyId = '' }
        discovery = [ordered]@{ days = 30; outputFolder = 'abstract-sentinel-discovery'; subscriptionReader = $true; workspaceResourceGroup = ''; pricePerGb = ''; reductionPct = ''; keepPct = '' }
        pieceParameters = [ordered]@{}
        install = [ordered]@{ mode = 'stacks'; keptByStack = [ordered]@{} }
    }
}
function Merge-AbsSettings {
    # Fill what a loaded file leaves out with the defaults, so an older or hand-written file still works.
    [CmdletBinding()]
    param([System.Collections.IDictionary]$Into, [System.Collections.IDictionary]$From)
    foreach ($k in @($From.Keys)) {
        $v = $From[$k]
        if ($Into.Contains($k) -and $Into[$k] -is [System.Collections.IDictionary] -and $v -is [System.Collections.IDictionary]) { Merge-AbsSettings -Into $Into[$k] -From $v }
        else { $Into[$k] = $v }
    }
}
function Test-AbsSettingsSecretFree {
    # A settings file holds no secret: refuse a key that names a secret and carries a value, and any value shaped like a token.
    [CmdletBinding()]
    [OutputType([string[]])]
    param([object]$Node, [string]$Path = '')
    $bad = @()
    if ($Node -is [System.Collections.IDictionary]) {
        foreach ($k in $Node.Keys) {
            $v = $Node[$k]
            $p = if ($Path) { "$Path.$k" } else { $k }
            if ($k -match '(?i)(secret|password|apikey|api_key|token|clientsecret)$' -and $v -is [string] -and $v) { $bad += $p }
            $bad += Test-AbsSettingsSecretFree -Node $v -Path $p
        }
    } elseif ($Node -is [string]) {
        if ($Node -match '^eyJ[A-Za-z0-9_\-]{10,}\.' -or $Node -match '(?i)^bearer ') { $bad += $Path }
    } elseif ($Node -is [System.Collections.IEnumerable]) {
        $i = 0; foreach ($x in $Node) { $bad += Test-AbsSettingsSecretFree -Node $x -Path "$Path[$i]"; $i++ }
    }
    return , $bad
}
function ConvertTo-AbsOrdered([object]$Node) {
    if ($Node -is [System.Management.Automation.PSCustomObject]) {
        $h = [ordered]@{}; foreach ($p in $Node.PSObject.Properties) { $h[$p.Name] = ConvertTo-AbsOrdered $p.Value }; return $h
    }
    if ($Node -is [System.Collections.IList] -and $Node -isnot [string]) { return , @($Node | ForEach-Object { ConvertTo-AbsOrdered $_ }) }
    return $Node
}
function Import-AbsSettings {
    [CmdletBinding()]
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { throw "Settings file $Path does not exist. Create one: abstract-sentinel settings new --settings $Path" }
    $raw = ConvertTo-AbsOrdered (Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json -Depth 50)
    $bad = Test-AbsSettingsSecretFree $raw
    if ($bad.Count) { throw "Settings file $Path holds a secret ($($bad -join ', ')). Remove it: secrets go in Key Vault, never in settings." }
    $s = New-AbsSettings
    # A file written before the fallback table choice keeps what its deployment did: no fallbackTable is sent,
    # so the template follows its store-once setting, which a file without one had off.
    $legacy = -not ($raw.Contains('intake') -and $raw.intake -is [System.Collections.IDictionary] -and $raw.intake.Contains('fallbackTable'))
    if ($legacy) { $s.intake.storeOnce = $false }
    Merge-AbsSettings -Into $s -From $raw
    if ($legacy) { $s.intake.fallbackTable = '' }
    if ($s.intake.fallbackTable -notin '', 'whenNeeded', 'always', 'off') { throw "Settings file ${Path}: intake.fallbackTable is whenNeeded, always or off, not '$($s.intake.fallbackTable)'." }
    return $s
}
function Export-AbsSettings {
    [CmdletBinding(SupportsShouldProcess)]
    param([System.Collections.IDictionary]$Settings, [string]$Path)
    $bad = Test-AbsSettingsSecretFree $Settings
    if ($bad.Count) { throw "Refusing to save: the settings hold a secret ($($bad -join ', '))." }
    if (-not $PSCmdlet.ShouldProcess($Path, 'save settings')) { return }
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    Set-Content -LiteralPath $Path -Value ($Settings | ConvertTo-Json -Depth 20) -Encoding utf8
}

# The full template's parameters from the settings (and back). Secure parameters are never exported or imported.
$script:SecureParams = @('abstractApiKey', 'abstractClientSecret')
function ConvertTo-AbsSolutionParameters {
    [CmdletBinding()]
    [OutputType([hashtable])]
    param([System.Collections.IDictionary]$Settings, [string]$Choice = '', [string]$WorkspaceRegion = '')
    $s = $Settings
    $ch = if ($Choice) { $Choice } else { $s.content.choice }
    $dp = $ch -ne 'content'; $ct = $ch -ne 'dataplane'
    $P = @{ deployDataPlane = $dp; deployContent = $ct; tags = @{ $script:TagKey = $script:TagValue }; workspaceName = $s.workspace.name
            dataCollectionEndpointName = $s.intake.dataCollectionEndpointName; dataCollectionRuleName = $s.intake.dataCollectionRuleName }
    if ($s.workspace.create -and -not $WorkspaceRegion) { $P.createWorkspace = $true; $P.location = $s.location; $P.workspaceRetentionDays = [int]$s.workspace.retentionDays }
    else { $P.createWorkspace = $false; if ($WorkspaceRegion) { $P.location = $WorkspaceRegion; $P.existingWorkspaceLocation = $WorkspaceRegion } }
    if ($s.identity.objectId) { $P.principalId = $s.identity.objectId }
    # What shapes the dataflows. Sent with content alone too: the template builds the ASim_AbstractEvent parser from them,
    # so it reads the tables the data plane stores events in.
    $fb = [string]$s.intake.fallbackTable
    $P.nativeVendors = @($s.intake.vendors); $P.laneFamilies = @($s.intake.families)
    $P.excludeAsimFromAbstractTable = [bool]$s.intake.storeOnce -or $fb -eq 'whenNeeded'
    if ($fb) { $P.fallbackTable = $fb }
    $schemas = @($s.intake.asim | Where-Object { $_ -and $_ -ne 'none' })
    if (-not $schemas.Count) { $P.enableAsim = $false } elseif ($schemas -contains 'all' -or $schemas -contains '*') { $P.enableAsim = $true; $P.asimSchemas = @('*') } else { $P.enableAsim = $true; $P.asimSchemas = $schemas }
    if ($dp) {
        if ($s.intake.lakeTable) { $P.lakeTableName = $s.intake.lakeTable; $P.lakeCategories = @($s.intake.lakeCategories) }
        if ($s.intake.contentHub) { $P.installContentHubSolutions = $true }
    }
    if ($ct) {
        $map = @{ connector = 'deployDataConnectors'; parsers = 'deployParsers'; 'analytics-rules' = 'deployAnalyticsRules'; 'hunting-queries' = 'deployHuntingQueries'; workbooks = 'deployWorkbooks'; 'automation-rules' = 'deployAutomationRules' }
        foreach ($k in $map.Keys) { $P[$map[$k]] = $k -in @($s.content.parts) }
        $P.deployPlaybooks = [bool]$s.playbooks.install
        # The template parameter grantSentinelAutomationRole: granted only when the settings opt in, and sent only when the template has it.
        if ($script:S -and $script:S.Manifest -and (@((Get-AbsItem -Id 'solution').params | ForEach-Object name) -contains 'grantSentinelAutomationRole')) { $P.grantSentinelAutomationRole = [bool]$s.playbooks.grantSentinelAutomationRole }
        $P.lookbackHours = [int]$s.playbooks.lookbackHours
        if ($s.abstract.vendorAccountId) { $P.abstractVendorAccountId = $s.abstract.vendorAccountId }
        if ($s.abstract.baseUrl) { $P.abstractBaseUrl = $s.abstract.baseUrl }
        if ($s.keyVault.name -and $s.playbooks.install) { $P.keyVaultSecretUri = "https://$($s.keyVault.name).vault.azure.net/secrets/$($s.keyVault.apiKeySecretName)" }
    }
    return $P
}
function Export-AbsArmParameters {
    [CmdletBinding(SupportsShouldProcess)]
    param([System.Collections.IDictionary]$Settings, [string]$Path)
    $P = ConvertTo-AbsSolutionParameters -Settings $Settings
    $doc = [ordered]@{ '$schema' = 'https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#'; contentVersion = '1.0.0.0'; parameters = [ordered]@{} }
    foreach ($k in ($P.Keys | Sort-Object)) { if ($k -notin $script:SecureParams) { $doc.parameters[$k] = @{ value = $P[$k] } } }
    if ($PSCmdlet.ShouldProcess($Path, 'write ARM parameters')) { Set-Content -LiteralPath $Path -Value ($doc | ConvertTo-Json -Depth 20) -Encoding utf8 }
    return $doc
}
function Import-AbsArmParameters {
    # An ARM parameters file for the full template into the settings. Secure values in the file are ignored, never kept.
    [CmdletBinding()]
    param([System.Collections.IDictionary]$Settings, [string]$Path)
    $j = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json -Depth 50
    $p = if ($j.PSObject.Properties['parameters']) { $j.parameters } else { $j }
    $v = @{}
    foreach ($x in $p.PSObject.Properties) { $v[$x.Name] = if ($x.Value -is [System.Management.Automation.PSCustomObject] -and $x.Value.PSObject.Properties['value']) { $x.Value.value } else { $x.Value } }
    $ignored = @($script:SecureParams | Where-Object { $v.ContainsKey($_) -and $v[$_] })
    $s = $Settings
    if ($v.ContainsKey('workspaceName')) { $s.workspace.name = [string]$v.workspaceName }
    if ($v.ContainsKey('createWorkspace')) { $s.workspace.create = [bool]$v.createWorkspace }
    if ($v.ContainsKey('workspaceRetentionDays')) { $s.workspace.retentionDays = [int]$v.workspaceRetentionDays }
    if ($v.ContainsKey('location') -and $v.location -notmatch '^\[') { $s.location = [string]$v.location }
    if ($v.ContainsKey('principalId')) { $s.identity.objectId = [string]$v.principalId }
    foreach ($pair in @(@('dataCollectionEndpointName', 'dataCollectionEndpointName'), @('dataCollectionRuleName', 'dataCollectionRuleName'))) { if ($v.ContainsKey($pair[0])) { $s.intake[$pair[1]] = [string]$v[$pair[0]] } }
    if ($v.ContainsKey('nativeVendors')) { $s.intake.vendors = @($v.nativeVendors) }
    if ($v.ContainsKey('laneFamilies')) { $s.intake.families = @($v.laneFamilies) }
    # excludeAsimFromAbstractTable defaulted to false in the template, so a file without it had store-once off.
    $s.intake.storeOnce = if ($v.ContainsKey('excludeAsimFromAbstractTable')) { [bool]$v.excludeAsimFromAbstractTable } else { $false }
    # A parameters file without fallbackTable keeps its deployment's behaviour (empty: follow excludeAsimFromAbstractTable).
    $s.intake.fallbackTable = if ($v.ContainsKey('fallbackTable')) { [string]$v.fallbackTable } else { '' }
    if ($v.ContainsKey('enableAsim')) { $s.intake.asim = if ($v.enableAsim) { if ($v.ContainsKey('asimSchemas') -and @($v.asimSchemas) -notcontains '*') { @($v.asimSchemas) } else { @('all') } } else { @() } }
    if ($v.ContainsKey('lakeTableName')) { $s.intake.lakeTable = [string]$v.lakeTableName }
    if ($v.ContainsKey('lakeCategories')) { $s.intake.lakeCategories = @($v.lakeCategories) }
    if ($v.ContainsKey('installContentHubSolutions')) { $s.intake.contentHub = [bool]$v.installContentHubSolutions }
    $dp = if ($v.ContainsKey('deployDataPlane')) { [bool]$v.deployDataPlane } else { $true }
    $ct = if ($v.ContainsKey('deployContent')) { [bool]$v.deployContent } else { $true }
    $s.content.choice = if ($dp -and $ct) { 'dataplane-content' } elseif ($dp) { 'dataplane' } else { 'content' }
    $map = @{ deployDataConnectors = 'connector'; deployParsers = 'parsers'; deployAnalyticsRules = 'analytics-rules'; deployHuntingQueries = 'hunting-queries'; deployWorkbooks = 'workbooks'; deployAutomationRules = 'automation-rules' }
    $parts = @($s.content.parts)
    foreach ($k in $map.Keys) { if ($v.ContainsKey($k)) { if ($v[$k]) { if ($map[$k] -notin $parts) { $parts += $map[$k] } } else { $parts = @($parts | Where-Object { $_ -ne $map[$k] }) } } }
    $s.content.parts = $parts
    if ($v.ContainsKey('deployPlaybooks')) { $s.playbooks.install = [bool]$v.deployPlaybooks }
    if ($v.ContainsKey('lookbackHours')) { $s.playbooks.lookbackHours = [int]$v.lookbackHours }
    if ($v.ContainsKey('abstractVendorAccountId')) { $s.abstract.vendorAccountId = [string]$v.abstractVendorAccountId }
    if ($v.ContainsKey('abstractBaseUrl')) { $s.abstract.baseUrl = [string]$v.abstractBaseUrl }
    if ($v.ContainsKey('keyVaultName') -and $v.keyVaultName) { $s.keyVault.name = [string]$v.keyVaultName }
    return [pscustomobject]@{ Settings = $s; IgnoredSecrets = $ignored }
}
