
# =====================================================================================================================
# Engines. Azure CLI (default: Cloud Shell's sign-in carries over) or Az PowerShell. Both deploy the same template files;
# they differ only in how the run signs in, previews and deploys. Every other Azure call is REST with the engine's token.
# =====================================================================================================================
$script:Resources = @{
    arm = 'https://management.azure.com/'; graph = 'https://graph.microsoft.com/'; vault = 'https://vault.azure.net'
    loganalytics = 'https://api.loganalytics.io'; storage = 'https://storage.azure.com'
}
function Get-AbsEngineLabel { if ($script:S -and $script:S.Engine -eq 'az') { 'Az PowerShell' } else { 'Azure CLI' } }

$script:AzExe = 'az'
function Invoke-AbsAzCli {
    # Runs az with the arguments given (never a secret: secrets go through private files). Returns exit code, stdout, stderr.
    # Bounded: a call that runs past TimeoutSec is stopped (exit code 124, said in words), and the wait ends when az exits even
    # if a process az left behind still holds its output pipe. "& az" waited for that pipe: a what-if sat 15 minutes after az
    # had gone (round 6, evidence 572; the same wait measured at 60 s against a test az that leaves a child).
    [CmdletBinding()]
    param([string[]]$Arguments, [int]$TimeoutSec = 0)
    if (-not $TimeoutSec) { $TimeoutSec = if ($Arguments -contains 'what-if') { 600 } else { 3600 } }
    Write-AbsLog ("az {0}" -f ($Arguments -join ' '))
    $exe = (Get-Command $script:AzExe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $psi = [System.Diagnostics.ProcessStartInfo]::new($exe)
    foreach ($a in $Arguments) { $psi.ArgumentList.Add($a) }
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true; $psi.RedirectStandardInput = $true; $psi.UseShellExecute = $false
    $p = [System.Diagnostics.Process]::new(); $p.StartInfo = $psi
    [void]$p.Start(); $p.StandardInput.Close()
    # Read both pipes in chunks: reading to the end would wait for a pipe a leftover child still holds.
    $rd = @(@{ R = $p.StandardOutput; B = [char[]]::new(65536); S = [System.Text.StringBuilder]::new(); T = $null; Done = $false },
        @{ R = $p.StandardError; B = [char[]]::new(65536); S = [System.Text.StringBuilder]::new(); T = $null; Done = $false })
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSec); $exitedAt = $null
    while ($true) {
        $got = $false
        foreach ($x in $rd) {
            if ($x.Done) { continue }
            if (-not $x.T) { $x.T = $x.R.ReadAsync($x.B, 0, $x.B.Length) }
            if ($x.T.Wait(100)) { $n = $x.T.Result; $x.T = $null; if ($n -le 0) { $x.Done = $true } else { [void]$x.S.Append($x.B, 0, $n); $got = $true } }
        }
        if (-not ($rd | Where-Object { -not $_.Done })) { break }
        if ($p.HasExited) {
            if (-not $exitedAt) { $exitedAt = [DateTime]::UtcNow }
            elseif (-not $got -and ([DateTime]::UtcNow - $exitedAt).TotalSeconds -gt 2) { Write-AbsLog 'az exited but its output pipe stayed open (a process it left holds it); not waiting for it.'; break }
        } elseif ([DateTime]::UtcNow -gt $deadline) {
            try { $p.Kill($true) } catch { Write-AbsLog "az stop: $($_.Exception.Message)" }
            $msg = "az $(@($Arguments | Select-Object -First 3) -join ' ') did not finish within $TimeoutSec s and was stopped."
            Write-AbsLog $msg
            return [pscustomobject]@{ ExitCode = 124; Out = ''; Err = $msg }
        }
    }
    $p.WaitForExit(5000) | Out-Null
    $o = $rd[0].S.ToString(); $e = $rd[1].S.ToString()
    $code = $p.ExitCode
    if ($code -ne 0) { Write-AbsLog "az exit $code $e" }
    return [pscustomobject]@{ ExitCode = $code; Out = $o.Trim(); Err = "$e".Trim() }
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
    param([ValidateSet('arm', 'graph', 'vault', 'loganalytics', 'storage')][string]$Resource = 'arm')
    $c = $script:S.Tokens[$Resource]
    if ($c -and $c.Expires -gt (Get-Date).ToUniversalTime().AddMinutes(5)) { return (ConvertFrom-AbsSecure $c.Token) }
    $url = $script:Resources[$Resource]
    if ($script:S.Engine -eq 'az') {
        Import-AbsAzModule
        # By type name: it works for an interactive sign-in and for one made with access tokens alike.
        $type = @{ arm = 'Arm'; graph = 'MSGraph'; vault = 'KeyVault'; loganalytics = 'OperationalInsightsEndpointResourceId' }[$Resource]
        $t = if ($Resource -in 'loganalytics', 'storage') { Get-AzAccessToken -ResourceUrl $url -ErrorAction Stop -WarningAction SilentlyContinue } else { Get-AzAccessToken -ResourceTypeName $type -ErrorAction Stop -WarningAction SilentlyContinue }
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
function Get-AbsProtectedGroups {
    # Groups this tool must never change, named outside the shipped module (the lab sets ABSTRACT_SENTINEL_PROTECTED_GROUPS).
    [CmdletBinding()]
    [OutputType([string[]])]
    param()
    return @(([string]$env:ABSTRACT_SENTINEL_PROTECTED_GROUPS) -split '[,;\s]+' | Where-Object { $_ })
}
function Invoke-AbsRest {
    [CmdletBinding()]
    param(
        [string]$Method = 'GET', [string]$Path, [AllowNull()][object]$Body = $null,
        [ValidateSet('arm', 'graph', 'vault', 'loganalytics', 'none')][string]$Resource = 'arm', [hashtable]$Headers = @{}, [switch]$Wait
    )
    $uri = if ($Path -match '^https://') { $Path } elseif ($Resource -eq 'graph') { 'https://graph.microsoft.com' + $Path } else { $script:Arm + $Path }
    # Every write this tool sends passes here, so the protected groups are enforced here rather than per command.
    if ($Method -in 'PUT', 'PATCH', 'DELETE' -and $Resource -eq 'arm' -and $uri -match '(?i)/resourceGroups/([^/?]+)') {
        $g = [uri]::UnescapeDataString($Matches[1])
        if ($g -in @(Get-AbsProtectedGroups)) { throw "$g is read-only for this tool (ABSTRACT_SENTINEL_PROTECTED_GROUPS): $Method refused." }
    }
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
    Add-AbsOperation -Method $Method -Uri $uri -Status $r.Status -Headers $r.Headers
    $json = $null
    if ($r.Text) { try { $json = $r.Text | ConvertFrom-Json -Depth 100 } catch { $json = $null } }
    return [pscustomobject]@{ Status = $r.Status; Json = $json; Text = $r.Text; Headers = $r.Headers }
}
function Add-AbsOperation {
    # Every Azure call with its correlation id: shown with --debug, kept in the JSON record and the diagnostic bundle.
    [CmdletBinding()]
    param([string]$Method, [string]$Uri, [int]$Status, [hashtable]$Headers = @{}, [string]$CorrelationId = '')
    if (-not $script:S) { return }
    $h = if ($Headers) { $Headers } else { @{} }
    $cid = if ($CorrelationId) { $CorrelationId } else { @($h['x-ms-correlation-request-id'], $h['client-request-id'], $h['request-id'], $h['x-ms-request-id'] | Where-Object { $_ }) | Select-Object -First 1 }
    $path = (Protect-AbsText ([string]$Uri)) -replace '\?.*$', ''
    $op = [pscustomobject]@{ time = (Get-Date).ToUniversalTime().ToString('o'); method = $Method; path = $path; status = $Status; correlationId = [string]$cid }
    $script:S.Operations.Add($op)
    Write-AbsTrace 'debug' ("{0} {1} -> {2} correlation {3}" -f $Method, $path, $Status, $(if ($cid) { $cid } else { '-' }))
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
    # A type missing from the map must fall back, not stop the run: under StrictMode a missing property throws.
    $m = $script:S.Manifest.apiVersions
    $p = if ($m) { $m.PSObject.Properties[$Type] } else { $null }
    $v = if ($p) { [string]$p.Value } else { '' }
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
    param([string]$Path = '')
    # Private from the moment it exists: mode 600 on Linux and macOS (created under umask 077 by install), an access list
    # for the current user alone on Windows. The caller deletes it. With -Path, that file (replaced if it exists).
    $f = if ($Path) { $Path } else { Join-Path ([IO.Path]::GetTempPath()) ('abs-' + [guid]::NewGuid().ToString('n') + '.json') }
    if ($Path -and (Test-Path -LiteralPath $f)) { Remove-Item -LiteralPath $f -Force }
    if (-not $PSCmdlet.ShouldProcess($f, 'create private file')) { return $f }
    if ($IsWindows) {
        $acl = [System.Security.AccessControl.FileSecurity]::new()
        $acl.SetAccessRuleProtection($true, $false)
        $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($me, 'FullControl', 'Allow'))
        $fs = [System.IO.FileSystemAclExtensions]::Create([System.IO.FileInfo]::new($f), [System.IO.FileMode]::CreateNew, [System.Security.AccessControl.FileSystemRights]::FullControl, [System.IO.FileShare]::None, 4096, [System.IO.FileOptions]::None, $acl)
        $fs.Dispose()
    } elseif ([System.IO.FileStreamOptions].GetProperty('UnixCreateMode')) {
        # PowerShell 7.3 and later (.NET 7): created with mode 600, never readable by others for a moment.
        $fs = [System.IO.File]::Open($f, [System.IO.FileStreamOptions]@{ Mode = 'CreateNew'; Access = 'Write'; UnixCreateMode = [System.IO.UnixFileMode]'UserRead, UserWrite' })
        $fs.Dispose()
    } else {
        # PowerShell 7.2: create, then 600 before anything is written to it.
        New-Item -ItemType File -Path $f -Force | Out-Null
        & chmod 600 $f
    }
    return $f
}
function New-AbsPrivateDir {
    # A new folder in the temporary folder, with a random name, readable by the current user alone (700).
    [CmdletBinding(SupportsShouldProcess)]
    [OutputType([string])]
    param()
    $d = Join-Path ([IO.Path]::GetTempPath()) ('abs-' + [guid]::NewGuid().ToString('n'))
    if (-not $PSCmdlet.ShouldProcess($d, 'create private folder')) { return $d }
    if (-not $IsWindows -and [System.IO.Directory].GetMethod('CreateDirectory', [type[]]@([string], [System.IO.UnixFileMode]))) {
        [void][System.IO.Directory]::CreateDirectory($d, [System.IO.UnixFileMode]'UserRead, UserWrite, UserExecute')
    } else {
        New-Item -ItemType Directory -Path $d | Out-Null
        if (-not $IsWindows) { & chmod 700 $d }
    }
    return $d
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
        # A what-if only reads, so one that ran out of time is asked once more before the run stops on it.
        if ($r.ExitCode -eq 124) { Write-AbsCheck "$($r.Err) Asking Azure once more."; $r = Invoke-AbsAzCli @('deployment', 'group', 'what-if', '-g', $ResourceGroup, '-n', $Name, '--template-file', $TemplateFile, '--parameters', "@$pf", '--no-pretty-print', '-o', 'json') }
    } finally { Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue }
    if ($r.ExitCode -ne 0) { throw (Protect-AbsText $r.Err) }
    $j = $r.Out | ConvertFrom-Json -Depth 100
    if ($j.PSObject.Properties['error'] -and $j.error) { throw (Protect-AbsText ($j.error | ConvertTo-Json -Depth 10 -Compress)) }
    return @($j.changes | ForEach-Object { [pscustomobject]@{ ChangeType = [string]$_.changeType; ResourceId = [string]$_.resourceId } })
}
function Invoke-AbsTemplateDeploy {
    # Deploy, as a plain deployment or (with -Stack) as an Azure deployment stack, and follow it live: each resource as it
    # starts and finishes, the deployment's correlation id, and the timeline for the report. Returns
    # {State, Outputs (hashtable), Error, CorrelationId}.
    [CmdletBinding()]
    param([string]$ResourceGroup, [string]$Name, [string]$TemplateFile, [hashtable]$Parameters, [string]$Stack = '',
        [ValidateSet('detachAll', 'deleteResources')][string]$Unmanage = 'detachAll')
    Write-AbsLog ("deploy {0} {1}{2}" -f $Name, $TemplateFile, $(if ($Stack) { " as stack $Stack ($Unmanage)" } else { '' }))
    $started = (Get-Date).ToUniversalTime()
    $previous = ''
    if ($Stack) {
        $old = Get-AbsArm "/subscriptions/$($script:S.Account.SubscriptionId)/resourceGroups/$ResourceGroup/providers/Microsoft.Resources/deploymentStacks/$Stack`?api-version=2024-03-01"
        if ($old -and $old.properties.PSObject.Properties['deploymentId']) { $previous = [string]$old.properties.deploymentId }
    }
    $job = $null
    if ($script:S.Engine -eq 'az') {
        Import-AbsAzModule
        try {
            if ($Stack) {
                $aou = if ($Unmanage -eq 'deleteResources') { 'DeleteResources' } else { 'DetachAll' }
                $job = New-AzResourceGroupDeploymentStack -Name $Stack -ResourceGroupName $ResourceGroup -TemplateFile $TemplateFile -TemplateParameterObject $Parameters -ActionOnUnmanage $aou -DenySettingsMode None -Force -AsJob -ErrorAction Stop -WarningAction SilentlyContinue
            } else {
                $job = New-AzResourceGroupDeployment -ResourceGroupName $ResourceGroup -Name $Name -TemplateFile $TemplateFile -TemplateParameterObject $Parameters -SkipTemplateParameterPrompt -AsJob -ErrorAction Stop -WarningAction SilentlyContinue
            }
        } catch { return [pscustomobject]@{ State = 'Failed'; Outputs = @{}; Error = (Protect-AbsText $_.Exception.Message); CorrelationId = '' } }
    } else {
        $pf = New-AbsPrivateFile
        try {
            Set-Content -LiteralPath $pf -Value (ConvertTo-AbsParameterFile $Parameters) -Encoding utf8
            $cmd = if ($Stack) { @('stack', 'group', 'create', '--name', $Stack, '-g', $ResourceGroup, '--template-file', $TemplateFile, '--parameters', "@$pf", '--action-on-unmanage', $Unmanage, '--deny-settings-mode', 'none', '--yes', '--no-wait', '-o', 'json') }
            else { @('deployment', 'group', 'create', '-g', $ResourceGroup, '-n', $Name, '--template-file', $TemplateFile, '--parameters', "@$pf", '--no-wait', '-o', 'json') }
            $r = Invoke-AbsAzCli $cmd
        } finally { Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue }
        if ($r.ExitCode -ne 0) { return [pscustomobject]@{ State = 'Failed'; Outputs = @{}; Error = (Protect-AbsText $r.Err); CorrelationId = '' } }
    }
    return (Wait-AbsDeployment -ResourceGroup $ResourceGroup -Name $Name -Stack $Stack -Since $started -PreviousDeployment $previous -Job $job)
}
function ConvertFrom-AbsDuration([string]$Iso) {
    # PT1M2.5S into seconds. A local match, so the caller's $Matches is never overwritten.
    $m = [regex]::Match($Iso, '^PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d\.]+)S)?$')
    if (-not $m.Success) { return [double]0 }
    $g = { param($i) if ($m.Groups[$i].Success) { [double]$m.Groups[$i].Value } else { [double]0 } }
    return [double]((& $g 1) * 3600 + (& $g 2) * 60 + (& $g 3))
}
function Get-AbsDeploymentProgress {
    # The operations of a deployment so far: how many are done and what is running now.
    [CmdletBinding()]
    [OutputType([object[]])]
    param([string]$DeploymentId)
    $ops = Get-AbsArm "$DeploymentId/operations?api-version=2021-04-01"
    $rows = @(@(Get-AbsList $ops) | Where-Object { $_.properties.PSObject.Properties['targetResource'] -and $_.properties.targetResource } | ForEach-Object {
            $p = $_.properties
            [pscustomobject]@{ resource = "$($p.targetResource.resourceType)/$($p.targetResource.resourceName)"; state = $(if ($p.PSObject.Properties['provisioningState']) { $p.provisioningState } else { '' })
                end = $(if ($p.PSObject.Properties['timestamp']) { [string]$p.timestamp } else { '' }); seconds = (ConvertFrom-AbsDuration $(if ($p.PSObject.Properties['duration']) { [string]$p.duration } else { '' })) } })
    return $rows
}
function Wait-AbsDeployment {
    [CmdletBinding()]
    param([string]$ResourceGroup, [string]$Name, [string]$Stack = '', [datetime]$Since = (Get-Date).ToUniversalTime(), [int]$TimeoutMinutes = 90,
        [string]$PreviousDeployment = '', [object]$Job = $null)
    $rg = "/subscriptions/$($script:S.Account.SubscriptionId)/resourceGroups/$ResourceGroup"
    $obj = if ($Stack) { "$rg/providers/Microsoft.Resources/deploymentStacks/$Stack`?api-version=2024-03-01" } else { "$rg/providers/Microsoft.Resources/deployments/$Name`?api-version=2021-04-01" }
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    # The poll reads its inputs from module scope, so it runs the same inside the Spectre spinner and without it.
    $script:WaitArgs = @{ obj = $obj; stack = $Stack; name = $Name; since = $Since; deadline = $deadline; previous = $PreviousDeployment; job = $Job }
    $poll = {
        param($ctx)
        $w = $script:WaitArgs
        $d = $null; $state = ''; $depId = ''; $last = ''; $fresh = $false; $jobError = ''
        while ((Get-Date) -lt $w.deadline) {
            # Az PowerShell (-AsJob): a job that failed before Azure started a new run (validation, 403) is the answer.
            if ($w.job -and $w.job.State -eq 'Failed' -and -not $fresh) {
                $why = $w.job.ChildJobs | ForEach-Object { if ($_.JobStateInfo.Reason) { $_.JobStateInfo.Reason.Message } } | Select-Object -First 1
                $jobError = if ($why) { [string]$why } elseif ($w.job.JobStateInfo.Reason) { $w.job.JobStateInfo.Reason.Message } else { 'the Az PowerShell job failed' }
                break
            }
            $d = Get-AbsArm $w.obj
            if ($d) {
                $p = $d.properties
                $state = [string]$p.provisioningState
                $depId = if ($w.stack) { if ($p.PSObject.Properties['deploymentId']) { [string]$p.deploymentId } else { '' } } else { [string]$d.id }
                # A stack is this run's once its deployment id differs from the one before the run.
                $fresh = if ($w.stack) { [bool]($depId -and $depId -ne $w.previous) } else { (-not $p.PSObject.Properties['timestamp']) -or ([datetime]$p.timestamp).ToUniversalTime() -ge $w.since.AddSeconds(-30) }
                $ops = @(if ($depId) { Get-AbsDeploymentProgress $depId })
                $done = @($ops | Where-Object state -In 'Succeeded', 'Failed').Count
                $run = @($ops | Where-Object state -NotIn 'Succeeded', 'Failed' | ForEach-Object resource) | Select-Object -First 1
                $text = "Deploying $(if ($w.stack) { "stack $($w.stack)" } else { $w.name }): $state, $done of $($ops.Count) resources done$(if ($run) { ", now $run" })"
                if ($text -ne $last) {
                    $last = $text
                    if ($ctx) { $ctx.Status = (Get-SpectreEscapedText $text); $ctx.Refresh() } else { Write-AbsInfo $text }
                    Write-AbsLog $text
                }
                if ($fresh -and $state -in 'Succeeded', 'Failed', 'Canceled') { break }
            }
            Start-Sleep -Seconds $(if ($script:S.PollSeconds) { $script:S.PollSeconds } else { 5 })
        }
        $script:WaitResult = @{ d = $d; state = $state; depId = $depId; fresh = $fresh; jobError = $jobError }
    }
    if ($script:S.Spectre) {
        Invoke-SpectreCommandWithStatus -Title 'Deploying' -Spinner 'Dots' -Color '#FF216B' -ScriptBlock { & $poll $args[0] } | Out-Null
    } else { & $poll $null }
    $d = $script:WaitResult.d; $state = $script:WaitResult.state; $depId = $script:WaitResult.depId
    if ($script:WaitResult.jobError) { return [pscustomobject]@{ State = 'Failed'; Outputs = @{}; Error = (Protect-AbsText $script:WaitResult.jobError); CorrelationId = '' } }
    if (-not $d) { return [pscustomobject]@{ State = 'Failed'; Outputs = @{}; Error = "The deployment $Name did not appear in Azure."; CorrelationId = '' } }
    # Never the record of an earlier run: without a run of this call's own, it timed out (its outputs would be stale).
    if (-not $script:WaitResult.fresh -or $state -notin 'Succeeded', 'Failed', 'Canceled') {
        return [pscustomobject]@{ State = 'TimedOut'; Outputs = @{}; Error = "No finished run of $(if ($Stack) { "stack $Stack" } else { $Name }) within $TimeoutMinutes minutes (last state '$state'$(if (-not $script:WaitResult.fresh) { ', the record is from an earlier run' })). Look in the portal: Deployments."; CorrelationId = '' }
    }
    $p = $d.properties
    $cid = if ($p.PSObject.Properties['correlationId']) { [string]$p.correlationId } else { '' }
    if (-not $cid -and $depId) { $dep = Get-AbsArm "$depId`?api-version=2021-04-01"; if ($dep) { $cid = [string]$dep.properties.correlationId } }
    foreach ($o in @(if ($depId) { Get-AbsDeploymentProgress $depId })) {
        $script:S.Timeline.Add([pscustomobject]@{ deployment = $(if ($Stack) { "stack $Stack" } else { $Name }); resource = $o.resource; state = $o.state; end = $o.end; seconds = $o.seconds })
    }
    Add-AbsOperation -Method 'DEPLOY' -Uri $(if ($depId) { $depId } else { $obj }) -Status $(if ($state -eq 'Succeeded') { 200 } else { 500 }) -CorrelationId $cid
    if ($cid) { Write-AbsInfo "Correlation id $cid (Azure support finds the deployment by it)." }
    $o = @{}
    if ($p.PSObject.Properties['outputs'] -and $p.outputs) { foreach ($x in $p.outputs.PSObject.Properties) { $o[$x.Name] = $x.Value.value } }
    if ($state -ne 'Succeeded') {
        $err = if ($p.PSObject.Properties['error'] -and $p.error) { $p.error | ConvertTo-Json -Depth 10 -Compress } else { "state $state" }
        return [pscustomobject]@{ State = $(if ($state) { $state } else { 'Failed' }); Outputs = $o; Error = (Protect-AbsText $err); CorrelationId = $cid }
    }
    return [pscustomobject]@{ State = 'Succeeded'; Outputs = $o; Error = ''; CorrelationId = $cid }
}

# ---------------------------------------------------------------------------------------------------------------------
# Log Analytics queries: the Azure CLI engine runs them with the log-analytics extension, Az PowerShell through the ARM
# query API. A table that does not exist yet answers with no rows, never an error.
# ---------------------------------------------------------------------------------------------------------------------
function Invoke-AbsLogQuery {
    [CmdletBinding()]
    param([string]$WorkspaceId, [string]$CustomerId, [string]$Query)
    if ($script:S.Engine -ne 'az' -and $CustomerId -and -not $IsWindows) {
        # One az process per query: whether the extension is there is asked once a run.
        if (-not $script:S.InMemory.ContainsKey('la-extension')) { $script:S.InMemory['la-extension'] = (Invoke-AbsAzCli @('extension', 'show', '--name', 'log-analytics', '--query', 'version', '-o', 'tsv')).ExitCode -eq 0 }
        if ($script:S.InMemory['la-extension']) {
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
