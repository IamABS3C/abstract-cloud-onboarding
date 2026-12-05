
# =====================================================================================================================
# Engines. Azure CLI (default: Cloud Shell's sign-in carries over) or Az PowerShell. Both deploy the same template files;
# they differ only in how the run signs in, previews and deploys. Every other Azure call is REST with the engine's token.
# =====================================================================================================================
$script:Resources = @{
    arm = 'https://management.azure.com/'; graph = 'https://graph.microsoft.com/'; vault = 'https://vault.azure.net'
    loganalytics = 'https://api.loganalytics.io'
}
function Get-AbsEngineLabel { if ($script:S -and $script:S.Engine -eq 'az') { 'Az PowerShell' } else { 'Azure CLI' } }

function Invoke-AbsAzCli {
    # Runs az with the arguments given (never a secret: secrets go through private files). Returns exit code, stdout, stderr.
    [CmdletBinding()]
    param([string[]]$Arguments)
    $err = New-TemporaryFile
    try {
        Write-AbsLog ("az {0}" -f ($Arguments -join ' '))
        $out = & az @Arguments 2> $err.FullName
        $code = $LASTEXITCODE
        $e = Get-Content -LiteralPath $err.FullName -Raw -ErrorAction SilentlyContinue
        if ($code -ne 0) { Write-AbsLog "az exit $code $e" }
        return [pscustomobject]@{ ExitCode = $code; Out = (($out | Out-String).Trim()); Err = "$e".Trim() }
    } finally { Remove-Item -LiteralPath $err.FullName -Force -ErrorAction SilentlyContinue }
}
function Test-AbsCommand([string]$Name) { [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

function Import-AbsAzModule {
    [CmdletBinding()]
    param()
    foreach ($m in 'Az.Accounts', 'Az.Resources') {
        if (Get-Module -Name $m) { continue }
        $pin = ($script:S.Manifest.pins.modules | Where-Object name -EQ $m).version
        $have = Get-Module -ListAvailable -Name $m | Sort-Object Version -Descending
        if (-not $have) { throw "The $m module is not installed. Run: abstract-sentinel setup install --items $m   (or choose 1, Setup checks)" }
        $pick = $have | Where-Object { $pin -and $_.Version -eq [version]$pin } | Select-Object -First 1
        if (-not $pick) { $pick = $have | Select-Object -First 1 }
        Import-Module $pick.Path -ErrorAction Stop -WarningAction SilentlyContinue | Out-Null
    }
}

# ---------------------------------------------------------------------------------------------------------------------
# Account and subscription
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsAccount {
    [CmdletBinding()]
    param()
    if ($script:S.Engine -eq 'az') {
        Import-AbsAzModule
        $c = Get-AzContext
        if (-not $c -or -not $c.Account) { return $null }
        return [pscustomobject]@{ User = $c.Account.Id; SubscriptionId = $c.Subscription.Id; SubscriptionName = $c.Subscription.Name; TenantId = $c.Tenant.Id }
    }
    if (-not (Test-AbsCommand az)) { throw 'The Azure CLI (az) is not installed. Use --engine az for Az PowerShell, or install the Azure CLI (Cloud Shell has it).' }
    $r = Invoke-AbsAzCli @('account', 'show', '-o', 'json')
    if ($r.ExitCode -ne 0 -or -not $r.Out) { return $null }
    $j = $r.Out | ConvertFrom-Json
    return [pscustomobject]@{ User = $j.user.name; SubscriptionId = $j.id; SubscriptionName = $j.name; TenantId = $j.tenantId }
}
function Set-AbsSubscription {
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Subscription)
    if (-not $PSCmdlet.ShouldProcess($Subscription, 'select subscription')) { return }
    if ($script:S.Engine -eq 'az') { Set-AzContext -Subscription $Subscription -ErrorAction Stop | Out-Null }
    else { $r = Invoke-AbsAzCli @('account', 'set', '--subscription', $Subscription); if ($r.ExitCode -ne 0) { throw "Subscription '$Subscription' is not one you can use: $($r.Err)" } }
    $script:S.Tokens = @{}
    $script:S.Account = Get-AbsAccount
}
function Get-AbsSubscriptionList {
    [CmdletBinding()]
    param()
    if ($script:S.Engine -eq 'az') { return @(Get-AzSubscription -ErrorAction SilentlyContinue | Where-Object State -EQ 'Enabled' | ForEach-Object { [pscustomobject]@{ Id = $_.Id; Name = $_.Name } }) }
    $r = Invoke-AbsAzCli @('account', 'list', '--query', "[?state=='Enabled'].{Id:id,Name:name}", '-o', 'json')
    if ($r.ExitCode -ne 0) { return @() }
    return @($r.Out | ConvertFrom-Json)
}
function Connect-AbsAzure {
    # Signed in and on the subscription the settings name. Throws with the command to run when not signed in.
    [CmdletBinding()]
    param()
    if ($script:S.Account) { return $script:S.Account }
    $a = Get-AbsAccount
    if (-not $a) {
        $how = if ($script:S.Engine -eq 'az') { 'Connect-AzAccount' } else { 'az login' }
        throw "Not signed in to Azure. Run: $how   (Cloud Shell is signed in already.)"
    }
    $script:S.Account = $a
    $want = $script:S.Settings.subscriptionId
    if ($want -and $want -ne $a.SubscriptionId) { Set-AbsSubscription -Subscription $want }
    if (-not $script:S.Settings.subscriptionId) { $script:S.Settings.subscriptionId = $script:S.Account.SubscriptionId }
    return $script:S.Account
}

# ---------------------------------------------------------------------------------------------------------------------
# Tokens and REST
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsToken {
    [CmdletBinding()]
    [OutputType([string])]
    param([ValidateSet('arm', 'graph', 'vault', 'loganalytics')][string]$Resource = 'arm')
    $c = $script:S.Tokens[$Resource]
    if ($c -and $c.Expires -gt (Get-Date).ToUniversalTime().AddMinutes(5)) { return (ConvertFrom-AbsSecure $c.Token) }
    $url = $script:Resources[$Resource]
    if ($script:S.Engine -eq 'az') {
        Import-AbsAzModule
        # By type name: it works for an interactive sign-in and for one made with access tokens alike.
        $type = @{ arm = 'Arm'; graph = 'MSGraph'; vault = 'KeyVault'; loganalytics = 'OperationalInsightsEndpointResourceId' }[$Resource]
        $t = if ($Resource -eq 'loganalytics') { Get-AzAccessToken -ResourceUrl $url -ErrorAction Stop -WarningAction SilentlyContinue } else { Get-AzAccessToken -ResourceTypeName $type -ErrorAction Stop -WarningAction SilentlyContinue }
        $plain = if ($t.Token -is [securestring]) { ConvertFrom-AbsSecure $t.Token } else { [string]$t.Token }
        $exp = if ($t.ExpiresOn) { $t.ExpiresOn.UtcDateTime } else { (Get-Date).ToUniversalTime().AddMinutes(30) }
    } else {
        $r = Invoke-AbsAzCli @('account', 'get-access-token', '--resource', $url, '-o', 'json')
        if ($r.ExitCode -ne 0) { throw "Could not get a token for $url from the Azure CLI: $($r.Err)" }
        $j = $r.Out | ConvertFrom-Json
        $plain = [string]$j.accessToken
        $exp = if ($j.PSObject.Properties['expires_on'] -and $j.expires_on) { [DateTimeOffset]::FromUnixTimeSeconds([long]$j.expires_on).UtcDateTime } else { (Get-Date).ToUniversalTime().AddMinutes(30) }
    }
    Register-AbsSecret $plain
    $script:S.Tokens[$Resource] = @{ Token = (ConvertTo-AbsSecure $plain); Expires = $exp }
    return $plain
}
function Invoke-AbsHttp {
    # The one place a web request is sent. Kept separate so the tests can stand in for the network.
    [CmdletBinding()]
    param([string]$Method, [string]$Uri, [hashtable]$Headers, [AllowNull()][object]$Body, [hashtable]$Form, [string]$ContentType = 'application/json')
    $a = @{ Method = $Method; Uri = $Uri; Headers = $Headers; SkipHttpErrorCheck = $true; TimeoutSec = 180; ErrorAction = 'Stop' }
    if ($Form) { $a.Form = $Form } elseif ($null -ne $Body) { $a.Body = $Body; $a.ContentType = $ContentType }
    $r = Invoke-WebRequest @a
    $hdr = @{}
    foreach ($k in $r.Headers.Keys) { $hdr[$k] = (@($r.Headers[$k]) -join ',') }
    $text = if ($r.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($r.Content) } else { [string]$r.Content }
    return [pscustomobject]@{ Status = [int]$r.StatusCode; Text = $text; Headers = $hdr }
}
function Invoke-AbsRest {
    [CmdletBinding()]
    param(
        [string]$Method = 'GET', [string]$Path, [AllowNull()][object]$Body = $null,
        [ValidateSet('arm', 'graph', 'vault', 'loganalytics', 'none')][string]$Resource = 'arm', [hashtable]$Headers = @{}, [switch]$Wait
    )
    $uri = if ($Path -match '^https://') { $Path } elseif ($Resource -eq 'graph') { 'https://graph.microsoft.com' + $Path } else { $script:Arm + $Path }
    $h = @{} + $Headers
    if ($Resource -ne 'none') { $h['Authorization'] = 'Bearer ' + (Get-AbsToken $Resource) }
    $payload = if ($null -eq $Body) { $null } elseif ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Depth 50 -Compress }
    $delay = 3
    for ($try = 1; $try -le 5; $try++) {
        Write-AbsLog "rest $Method $uri"
        try { $r = Invoke-AbsHttp -Method $Method -Uri $uri -Headers $h -Body $payload }
        catch {
            if ($try -lt 5) { Write-AbsLog "rest error $($_.Exception.Message); retry"; Start-Sleep -Seconds $delay; $delay *= 2; continue }
            throw
        }
        if ($r.Status -in 429, 500, 502, 503, 504 -and $try -lt 5) { Write-AbsLog "rest $($r.Status); retry"; Start-Sleep -Seconds $delay; $delay *= 2; continue }
        break
    }
    if ($r.Status -ge 300) { Write-AbsLog ("rest {0} {1} -> {2} {3}" -f $Method, $uri, $r.Status, ($r.Text | Select-Object -First 1)) }
    if ($Wait -and $r.Status -in 201, 202) {
        $poll = if ($r.Headers['Azure-AsyncOperation']) { $r.Headers['Azure-AsyncOperation'] } elseif ($r.Headers['Location']) { $r.Headers['Location'] } else { '' }
        if ($poll) {
            for ($i = 0; $i -lt 120; $i++) {
                Start-Sleep -Seconds 5
                $p = Invoke-AbsHttp -Method GET -Uri $poll -Headers @{ Authorization = 'Bearer ' + (Get-AbsToken $Resource) } -Body $null
                if ($p.Status -eq 202) { continue }
                $pj = if ($p.Text) { try { $p.Text | ConvertFrom-Json -Depth 100 } catch { $null } } else { $null }
                $st = if ($pj -and $pj.PSObject.Properties['status']) { $pj.status } else { '' }
                if ($st -in 'InProgress', 'Running', 'Accepted') { continue }
                $r = [pscustomobject]@{ Status = $(if ($st -eq 'Failed') { 500 } else { $p.Status }); Text = $p.Text; Headers = $p.Headers }
                break
            }
        }
    }
    $json = $null
    if ($r.Text) { try { $json = $r.Text | ConvertFrom-Json -Depth 100 } catch { $json = $null } }
    return [pscustomobject]@{ Status = $r.Status; Json = $json; Text = $r.Text; Headers = $r.Headers }
}
function Get-AbsArm {
    # A GET that returns the object, or $null when it does not exist (404) or cannot be read.
    [CmdletBinding()]
    param([string]$Path)
    $r = Invoke-AbsRest -Method GET -Path $Path
    if ($r.Status -eq 200) { return $r.Json }
    return $null
}
function Get-AbsApiVersion([string]$Type) {
    $v = $script:S.Manifest.apiVersions.$Type
    if (-not $v) { $v = '2021-04-01' }
    return $v
}
function Get-AbsResourceType {
    # The full type of a resource id, for example Microsoft.SecurityInsights/alertRules from a workspace-nested id.
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Id)
    $parts = $Id.Trim('/') -split '/'
    $p = [array]::LastIndexOf([string[]]@($parts | ForEach-Object { $_.ToLowerInvariant() }), 'providers')
    if ($p -lt 0) { return '' }
    $ns = $parts[$p + 1]
    $types = @()
    for ($i = $p + 2; $i -lt $parts.Count; $i += 2) { $types += $parts[$i] }
    return "$ns/$($types -join '/')"
}

# ---------------------------------------------------------------------------------------------------------------------
# Template previews and deployments: the one place the engines differ in what they run.
# ---------------------------------------------------------------------------------------------------------------------
function New-AbsPrivateFile {
    [CmdletBinding(SupportsShouldProcess)]
    [OutputType([string])]
    param()
    $f = Join-Path ([IO.Path]::GetTempPath()) ('abs-' + [guid]::NewGuid().ToString('n') + '.json')
    if (-not $PSCmdlet.ShouldProcess($f, 'create private file')) { return $f }
    New-Item -ItemType File -Path $f -Force | Out-Null
    if (-not $IsWindows) { & chmod 600 $f }
    return $f
}
function ConvertTo-AbsParameterFile {
    # The ARM parameters document for the Azure CLI. Secure values are written to a private file the caller deletes.
    [CmdletBinding()]
    [OutputType([string])]
    param([hashtable]$Parameters)
    $p = [ordered]@{}
    foreach ($k in ($Parameters.Keys | Sort-Object)) {
        $v = $Parameters[$k]
        if ($v -is [securestring]) { $v = ConvertFrom-AbsSecure $v }
        $p[$k] = @{ value = $v }
    }
    $doc = [ordered]@{ '$schema' = 'https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#'; contentVersion = '1.0.0.0'; parameters = $p }
    return ($doc | ConvertTo-Json -Depth 50)
}
function Get-AbsShownParameters([hashtable]$Parameters) {
    $shown = [ordered]@{}
    foreach ($k in ($Parameters.Keys | Sort-Object)) { $shown[$k] = if ($Parameters[$k] -is [securestring]) { '(hidden)' } else { $Parameters[$k] } }
    return $shown
}
function Invoke-AbsTemplatePreview {
    # what-if. Returns the changes as {ChangeType, ResourceId}, or throws with Azure's reason.
    [CmdletBinding()]
    param([string]$ResourceGroup, [string]$Name, [string]$TemplateFile, [hashtable]$Parameters)
    Write-AbsLog ("what-if {0} {1} parameters {2}" -f $Name, $TemplateFile, ((Get-AbsShownParameters $Parameters) | ConvertTo-Json -Depth 20 -Compress))
    if ($script:S.Engine -eq 'az') {
        Import-AbsAzModule
        $wi = Get-AzResourceGroupDeploymentWhatIfResult -ResourceGroupName $ResourceGroup -Name $Name -TemplateFile $TemplateFile -TemplateParameterObject $Parameters -ErrorAction Stop -WarningAction SilentlyContinue
        if ($wi.Error) { throw (Protect-AbsText (($wi.Error | ConvertTo-Json -Depth 10 -Compress))) }
        return @($wi.Changes | ForEach-Object { [pscustomobject]@{ ChangeType = [string]$_.ChangeType; ResourceId = [string]$_.FullyQualifiedResourceId } })
    }
    $pf = New-AbsPrivateFile
    try {
        Set-Content -LiteralPath $pf -Value (ConvertTo-AbsParameterFile $Parameters) -Encoding utf8
        $r = Invoke-AbsAzCli @('deployment', 'group', 'what-if', '-g', $ResourceGroup, '-n', $Name, '--template-file', $TemplateFile, '--parameters', "@$pf", '--no-pretty-print', '-o', 'json')
    } finally { Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue }
    if ($r.ExitCode -ne 0) { throw (Protect-AbsText $r.Err) }
    $j = $r.Out | ConvertFrom-Json -Depth 100
    if ($j.PSObject.Properties['error'] -and $j.error) { throw (Protect-AbsText ($j.error | ConvertTo-Json -Depth 10 -Compress)) }
    return @($j.changes | ForEach-Object { [pscustomobject]@{ ChangeType = [string]$_.changeType; ResourceId = [string]$_.resourceId } })
}
function Invoke-AbsTemplateDeploy {
    # Deploy. Returns {State, Outputs (hashtable), Error}.
    [CmdletBinding()]
    param([string]$ResourceGroup, [string]$Name, [string]$TemplateFile, [hashtable]$Parameters)
    Write-AbsLog ("deploy {0} {1}" -f $Name, $TemplateFile)
    if ($script:S.Engine -eq 'az') {
        Import-AbsAzModule
        try {
            $d = New-AzResourceGroupDeployment -ResourceGroupName $ResourceGroup -Name $Name -TemplateFile $TemplateFile -TemplateParameterObject $Parameters -SkipTemplateParameterPrompt -ErrorAction Stop -WarningAction SilentlyContinue
        } catch { return [pscustomobject]@{ State = 'Failed'; Outputs = @{}; Error = (Protect-AbsText $_.Exception.Message) } }
        $o = @{}
        if ($d.Outputs) { foreach ($k in $d.Outputs.Keys) { $v = $d.Outputs[$k].Value; $o[$k] = if ($v -is [Newtonsoft.Json.Linq.JToken]) { $v.ToString() | ConvertFrom-Json -Depth 50 } else { $v } } }
        return [pscustomobject]@{ State = [string]$d.ProvisioningState; Outputs = $o; Error = '' }
    }
    $pf = New-AbsPrivateFile
    try {
        Set-Content -LiteralPath $pf -Value (ConvertTo-AbsParameterFile $Parameters) -Encoding utf8
        $r = Invoke-AbsAzCli @('deployment', 'group', 'create', '-g', $ResourceGroup, '-n', $Name, '--template-file', $TemplateFile, '--parameters', "@$pf", '-o', 'json')
    } finally { Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue }
    if ($r.ExitCode -ne 0) { return [pscustomobject]@{ State = 'Failed'; Outputs = @{}; Error = (Protect-AbsText $r.Err) } }
    $j = $r.Out | ConvertFrom-Json -Depth 100
    $o = @{}
    if ($j.properties.outputs) { foreach ($p in $j.properties.outputs.PSObject.Properties) { $o[$p.Name] = $p.Value.value } }
    return [pscustomobject]@{ State = [string]$j.properties.provisioningState; Outputs = $o; Error = '' }
}

# ---------------------------------------------------------------------------------------------------------------------
# Log Analytics queries: the Azure CLI engine runs them with the log-analytics extension, Az PowerShell through the ARM
# query API. A table that does not exist yet answers with no rows, never an error.
# ---------------------------------------------------------------------------------------------------------------------
function Invoke-AbsLogQuery {
    [CmdletBinding()]
    param([string]$WorkspaceId, [string]$CustomerId, [string]$Query)
    if ($script:S.Engine -ne 'az' -and $CustomerId -and -not $IsWindows) {
        $ext = Invoke-AbsAzCli @('extension', 'show', '--name', 'log-analytics', '--query', 'version', '-o', 'tsv')
        if ($ext.ExitCode -eq 0) {
            $r = Invoke-AbsAzCli @('monitor', 'log-analytics', 'query', '--workspace', $CustomerId, '--analytics-query', $Query, '-o', 'json')
            if ($r.ExitCode -eq 0) { return @($r.Out | ConvertFrom-Json -Depth 50 | ForEach-Object { $h = [ordered]@{}; foreach ($p in $_.PSObject.Properties) { if ($p.Name -ne 'TableName') { $h[$p.Name] = $p.Value } }; [pscustomobject]$h }) }
            Write-AbsLog "log-analytics query failed; answering through the ARM query API: $($r.Err)"
        }
    }
    $r = Invoke-AbsRest -Method POST -Path "$WorkspaceId/api/query?api-version=2020-08-01" -Body @{ query = $Query }
    if ($r.Status -ne 200 -or -not $r.Json) { return @() }
    $t = @($r.Json.tables)[0]
    if (-not $t) { return @() }
    # The ARM query API names them ColumnName (Tables/Columns/Rows); the Log Analytics API names them name.
    $cols = @($t.columns | ForEach-Object { if ($_.PSObject.Properties['ColumnName']) { $_.ColumnName } else { $_.name } })
    return @($t.rows | ForEach-Object { $row = $_; $h = [ordered]@{}; for ($i = 0; $i -lt $cols.Count; $i++) { $h[$cols[$i]] = $row[$i] }; [pscustomobject]$h })
}
