#Requires -Version 7.2
<#
.SYNOPSIS
    Abstract Security for Microsoft Sentinel: guided menu installer (PowerShell 7 and the Az module).

.DESCRIPTION
    Runs in Azure Cloud Shell (PowerShell) or on any machine with PowerShell 7, Az.Accounts and Az.Resources, signed in
    with Connect-AzAccount. Every choice is explained, has a default and is checked; nothing in Azure changes until you
    confirm. Each run writes a log file; no secret is ever written to it.

    Menu: prerequisites, workspace, full deployment (the portal form's choices), one piece, the Abstract settings, check it
    worked, rerun or update, remove what it created, Sentinel Discovery. -Action runs one of them and exits, so a run can
    be scripted with -NonInteractive and -Yes.

    @@GENERATED@@

    Exit codes: 0 done, 1 a step failed, 2 bad parameters, 4 a prerequisite is missing, 5 stopped before a change.

.EXAMPLE
    ./abstract-sentinel-menu.ps1

.EXAMPLE
    ./abstract-sentinel-menu.ps1 -NonInteractive -Yes -Action deploy -ResourceGroup abstract-sentinel -CreateWorkspace -Location eastus -Vendors okta,csl-cef -StoreOnce

.EXAMPLE
    ./abstract-sentinel-menu.ps1 -NonInteractive -Yes -Action piece -ResourceGroup abstract-sentinel -Workspace my-ws -Piece rule-high-or-critical
#>
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '', Justification = 'An interactive menu writes coloured text to the console; results go to the log file.')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseShouldProcessForStateChangingFunctions', '', Justification = 'Every change asks through Confirm-Change, which honours -Yes and -NonInteractive.')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', '', Justification = 'The script parameters are read inside the menu functions, which the rule does not follow.')]
[CmdletBinding()]
param(
    [ValidateSet('', 'prereqs', 'workspace', 'deploy', 'piece', 'settings', 'check', 'update', 'remove', 'discovery')]
    [string]$Action = '',
    [switch]$NonInteractive,
    [switch]$Yes,
    [switch]$WhatIfOnly,
    [string]$Subscription = '',
    [string]$ResourceGroup = '',
    [string]$Location = '',
    [string]$Workspace = '',
    [switch]$CreateWorkspace,
    [ValidateSet('', 'dataplane', 'content', 'dataplane-content', 'everything')]
    [string]$Choice = '',
    [string[]]$Vendors,
    [string[]]$Families,
    [switch]$StoreOnce,
    [string[]]$Asim,
    [string]$LakeTable = '',
    [string[]]$LakeCategories,
    [string[]]$Content,
    [ValidateSet('', 'yes', 'no')]
    [string]$Playbooks = '',
    [string]$VendorAccount = '',
    [string]$PrincipalId = '',
    [switch]$ContentHub,
    [string]$Piece = '',
    [hashtable]$PieceParameters = @{},
    [string]$AppName = '',
    [string]$ClientId = '',
    [string]$OutputFolder = '.',
    [string[]]$Remove,
    [string]$TemplateBase = '',
    [string]$LogFile = '',
    [ValidateSet('', 'vendors', 'families', 'asim', 'lake', 'pieces')]
    [string]$List = ''
)

Set-StrictMode -Version 3.0
$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------------------------------------------------------------
# Data (generated from the same files as the portal form: build_forms.py, pieces/catalog.json, azuredeploy.json)
# ---------------------------------------------------------------------------------------------------------------------
# @@DATA@@

$script:Deployment = 'azure-destination-sentinel-solution'
$script:TagKey = 'abstract-created-by'
$script:TagValue = 'abstract-sentinel-menu'
$script:Interactive = -not $NonInteractive
$script:Arm = 'https://management.azure.com'

# ---------------------------------------------------------------------------------------------------------------------
# Output, colour and the log
# ---------------------------------------------------------------------------------------------------------------------
$useColour = (-not $env:NO_COLOR) -and ($env:TERM -ne 'dumb') -and $Host.UI.SupportsVirtualTerminal -and -not [Console]::IsOutputRedirected
$e = [char]27
$script:C = if ($useColour) {
    @{ Pink = "$e[38;2;255;33;107m"; Teal = "$e[38;2;1;230;157m"; Amber = "$e[38;2;245;198;30m"; Bold = "$e[1m"; Dim = "$e[2m"; Off = "$e[0m" }
} else { @{ Pink = ''; Teal = ''; Amber = ''; Bold = ''; Dim = ''; Off = '' } }

if ($List) {
    switch ($List) {
        'vendors' { $script:Data.vendors | ForEach-Object { '{0,-24} {1,-40} family {2,-9} {3}' -f $_.option, $_.label, $_.family, $_.tables } }
        'families' { $script:Data.families | ForEach-Object { '{0,-10} {1}' -f $_.id, $_.text } }
        'asim' { $script:Data.asim | ForEach-Object { '{0,-16} {1}' -f $_.id, $_.text } }
        'lake' { $script:Data.lake | ForEach-Object { '{0,-16} {1}' -f $_.id, $_.text } }
        'pieces' { $script:Data.pieces | ForEach-Object { '{0,-38} {1,-9} {2}' -f $_.id, $_.group, $_.label } }
    }
    exit 0
}

if (-not $LogFile) { $LogFile = Join-Path (Get-Location) ('abstract-sentinel-menu-{0}.log' -f (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')) }
New-Item -ItemType File -Path $LogFile -Force | Out-Null
if (-not $IsWindows) { & chmod 600 $LogFile 2>$null }
$script:Log = $LogFile

function Write-MenuLog([string]$Text) { Add-Content -Path $script:Log -Value ('{0} {1}' -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'), $Text) }
function Write-Say([string]$Text) { Write-Host $Text; Write-MenuLog "say: $Text" }
function Write-Ok([string]$Text) { Write-Host ("  {0}OK{1}    {2}" -f $script:C.Teal, $script:C.Off, $Text); Write-MenuLog "ok: $Text" }
function Write-Check([string]$Text) { Write-Host ("  {0}CHECK{1} {2}" -f $script:C.Amber, $script:C.Off, $Text); Write-MenuLog "warn: $Text" }
function Write-Fail([string]$Text) { Write-Host ("  {0}ERROR{1} {2}" -f $script:C.Pink, $script:C.Off, $Text); Write-MenuLog "error: $Text" }
function Write-Explain([string]$Text) {
    $line = ''
    foreach ($w in ($Text -split '\s+')) {
        if (($line.Length + $w.Length) -gt 98) { Write-Host ("  {0}{1}{2}" -f $script:C.Dim, $line.TrimEnd(), $script:C.Off); $line = '' }
        $line += "$w "
    }
    if ($line.Trim()) { Write-Host ("  {0}{1}{2}" -f $script:C.Dim, $line.TrimEnd(), $script:C.Off) }
}
function Write-Heading([string]$Text) { Write-Host ''; Write-Host ("{0}{1}{2}{3}" -f $script:C.Pink, $script:C.Bold, $Text, $script:C.Off); Write-MenuLog "== $Text" }
function Show-Banner {
    $p = $script:C.Pink + $script:C.Bold; $o = $script:C.Off
    Write-Host "$p    _    _         _                  _     $o"
    Write-Host "$p   / \  | |__  ___| |_ _ __ __ _  ___| |_   $o"
    Write-Host "$p  / _ \ | '_ \/ __| __| '__/ _`` |/ __| __|  $o"
    Write-Host "$p / ___ \| |_) \__ \ |_| | | (_| | (__| |_   $o"
    Write-Host "$p/_/   \_\_.__/|___/\__|_|  \__,_|\___|\__|  $o"
    Write-Host ("{0}Abstract Security for Microsoft Sentinel{1}  {2}guided installer {3}{1}" -f $script:C.Bold, $o, $script:C.Dim, $script:Data.version)
    Write-Host ("{0}Log file: {1}{2}" -f $script:C.Dim, $script:Log, $o)
}
function Get-Text([string]$Key) { $script:Data.texts.$Key }

# ---------------------------------------------------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------------------------------------------------
function Read-Value([string]$Question, [string]$Default = '', [string]$Pattern = '', [string]$Message = 'That value is not valid.') {
    if (-not $script:Interactive) { return $Default }
    while ($true) {
        $a = Read-Host -Prompt ($(if ($Default) { "$Question [$Default]" } else { $Question }))
        if (-not $a) { $a = $Default }
        if (-not $Pattern -or $a -match $Pattern) { Write-MenuLog "answer: $Question = $a"; return $a }
        Write-Fail "$Message Try again."
    }
}
function Read-Secret([string]$Question) {
    if (-not $script:Interactive) { return $null }
    $s = Read-Host -Prompt "$Question (typing is hidden)" -AsSecureString
    Write-MenuLog "answer: $Question = (hidden)"
    return $s
}
function Read-YesNo([string]$Question, [bool]$Default = $false) {
    if (-not $script:Interactive) { return $Default }
    while ($true) {
        $a = (Read-Host -Prompt ("$Question [{0}]" -f $(if ($Default) { 'Y/n' } else { 'y/N' }))).Trim().ToLowerInvariant()
        if (-not $a) { $a = if ($Default) { 'y' } else { 'n' } }
        if ($a -in 'y', 'yes') { Write-MenuLog "answer: $Question = yes"; return $true }
        if ($a -in 'n', 'no') { Write-MenuLog "answer: $Question = no"; return $false }
        Write-Fail 'Answer y or n.'
    }
}
function Confirm-Change([string]$What) {
    Write-Host ''; Write-Say ("{0}About to change Azure:{1} {2}" -f $script:C.Bold, $script:C.Off, $What)
    if ($Yes) { Write-MenuLog 'confirmed by -Yes'; return $true }
    if (-not $script:Interactive) { Write-Fail 'Stopped before the change: add -Yes to allow it.'; exit 5 }
    return (Read-YesNo 'Go ahead' $false)
}
function Select-One([string]$Question, [object[]]$Items, [int]$Default = 1) {
    # Items: objects with value and label
    if (-not $script:Interactive) { return $Items[$Default - 1].value }
    for ($i = 0; $i -lt $Items.Count; $i++) { Write-Host ('  {0,2}. {1}' -f ($i + 1), $Items[$i].label) }
    while ($true) {
        $a = Read-Value "$Question (1-$($Items.Count))" "$Default" '^[0-9]+$' 'Type a number from the list.'
        if ([int]$a -ge 1 -and [int]$a -le $Items.Count) { return $Items[[int]$a - 1].value }
        Write-Fail "Type a number from 1 to $($Items.Count)."
    }
}
function Select-Many([string]$Question, [object[]]$Items, [string[]]$Default = @()) {
    $Default = @($Default | Where-Object { $_ })   # a missing earlier value arrives as one empty entry
    if (-not $script:Interactive) { return , @($Default) }
    for ($i = 0; $i -lt $Items.Count; $i++) { Write-Host ('  {0,2}. {1}' -f ($i + 1), $Items[$i].label) }
    Write-Explain "Type numbers or names separated by commas, 'all', or 'none'."
    $values = @($Items | ForEach-Object { $_.value })
    while ($true) {
        $a = Read-Value $Question ($(if ($Default.Count) { $Default -join ',' } else { 'none' }))
        if ($a -eq 'none' -or -not $a) { return , @() }
        if ($a -eq 'all') { return , $values }
        $sel = @(); $bad = $false
        foreach ($x in ($a -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })) {
            if ($x -match '^[0-9]+$' -and [int]$x -ge 1 -and [int]$x -le $Items.Count) { $x = $Items[[int]$x - 1].value }
            if ($x -in $values) { $sel += $x } else { Write-Fail "'$x' is not in the list."; $bad = $true }
        }
        if (-not $bad) { return , $sel }
    }
}

# ---------------------------------------------------------------------------------------------------------------------
# Templates: beside this script, or the public repository
# ---------------------------------------------------------------------------------------------------------------------
if (-not $TemplateBase) {
    $local = Join-Path $PSScriptRoot '../..'
    $TemplateBase = if (Test-Path (Join-Path $local 'azure-destination-sentinel-solution/azuredeploy.json')) { (Resolve-Path $local).Path } else { ($script:Data.rawHost + $script:Data.rawPath) }
}
$script:IsUrl = $TemplateBase -match '^https?://'
function Get-TemplateSplat([string]$Path) {
    if ($script:IsUrl) { return @{ TemplateUri = ($TemplateBase.TrimEnd('/') + '/' + $Path) } }
    $f = Join-Path $TemplateBase $Path
    if (-not (Test-Path $f)) { throw "Template $f is missing. Download the whole folder, or leave out -TemplateBase." }
    return @{ TemplateFile = $f }
}
function Get-RemoteFile([string]$Path, [string]$Destination) {
    if ($script:IsUrl) { Invoke-WebRequest -Uri ($TemplateBase.TrimEnd('/') + '/' + $Path) -OutFile $Destination -UseBasicParsing | Out-Null }
    else { Copy-Item (Join-Path $TemplateBase $Path) $Destination }
}

# ---------------------------------------------------------------------------------------------------------------------
# Azure state
# ---------------------------------------------------------------------------------------------------------------------
$script:State = @{ Sub = ''; SubName = ''; RG = $ResourceGroup; Loc = $Location; WS = $Workspace; CreateWS = [bool]$CreateWorkspace; WSExists = $false; WSRegion = ''; WSId = ''; Prev = $null }

function Assert-Login {
    foreach ($m in 'Az.Accounts', 'Az.Resources') {
        if (-not (Get-Module -ListAvailable -Name $m)) { Write-Fail "The $m module is not installed. Run: Install-Module Az -Scope CurrentUser   (Cloud Shell has it.)"; exit 4 }
    }
    Import-Module Az.Accounts, Az.Resources -ErrorAction Stop | Out-Null
    $ctx = Get-AzContext
    if (-not $ctx) { Write-Fail 'PowerShell is not signed in to Azure. Run: Connect-AzAccount   (Cloud Shell is signed in already.)'; exit 4 }
    try { Get-AzResourceGroup -ErrorAction Stop | Select-Object -First 1 | Out-Null }
    catch { Write-MenuLog "sign-in check: $_"; Write-Fail "The Azure sign-in no longer works ($($_.Exception.Message)). Run: Connect-AzAccount, then start the menu again."; exit 4 }
    if ($Subscription) {
        try { $ctx = Set-AzContext -Subscription $Subscription -ErrorAction Stop } catch { Write-Fail "Subscription '$Subscription' is not one you can use. List yours: Get-AzSubscription"; exit 4 }
    }
    $script:State.Sub = $ctx.Subscription.Id; $script:State.SubName = $ctx.Subscription.Name
    return $ctx
}
function Invoke-Arm([string]$Method, [string]$Path, [object]$Body = $null) {
    $args_ = @{ Method = $Method; Path = $Path }
    if ($null -ne $Body) { $args_.Payload = ($Body | ConvertTo-Json -Depth 20 -Compress) }
    Write-MenuLog "rest $Method $Path"
    $r = Invoke-AzRestMethod @args_
    if ($r.StatusCode -ge 300) { Write-MenuLog ("rest {0} -> {1} {2}" -f $Path, $r.StatusCode, $r.Content); return $null }
    if ($r.Content) { return ($r.Content | ConvertFrom-Json -Depth 50) } else { return @{} }
}
function Select-Subscription {
    Write-Heading 'Subscription'
    Write-Explain 'The Azure subscription that holds (or will hold) the Microsoft Sentinel workspace.'
    $subs = @(Get-AzSubscription -ErrorAction SilentlyContinue | Where-Object State -EQ 'Enabled')
    if ($script:Interactive -and -not $Subscription -and $subs.Count -gt 1) {
        $items = @($subs | ForEach-Object { [pscustomobject]@{ value = $_.Id; label = "$($_.Name) ($($_.Id))" } })
        $def = [Math]::Max(1, [array]::IndexOf(@($subs.Id), $script:State.Sub) + 1)
        $pick = Select-One 'Subscription' $items $def
        $ctx = Set-AzContext -Subscription $pick
        $script:State.Sub = $ctx.Subscription.Id; $script:State.SubName = $ctx.Subscription.Name
    }
    Write-Ok "Subscription $($script:State.SubName) ($($script:State.Sub))"
}
function Select-ResourceGroup([switch]$ExistingOnly) {
    Write-Heading 'Resource group'
    Write-Explain 'The resource group of the Microsoft Sentinel workspace. Everything this installer creates goes in it.'
    if (-not $script:State.RG) { $script:State.RG = Read-Value 'Resource group name' 'abstract-sentinel' '^[-A-Za-z0-9._()]{1,90}$' 'Use up to 90 letters, digits, - _ . ( )' }
    $g = Get-AzResourceGroup -Name $script:State.RG -ErrorAction SilentlyContinue
    if ($g) { if (-not $script:State.Loc) { $script:State.Loc = $g.Location }; Write-Ok "Resource group $($g.ResourceGroupName) ($($g.Location))"; return $true }
    if ($ExistingOnly) { Write-Fail "Resource group $($script:State.RG) does not exist in this subscription. Check its name: Get-AzResourceGroup | Select ResourceGroupName"; return $false }
    Write-Check "Resource group $($script:State.RG) does not exist yet."
    if (-not $script:State.Loc) { $script:State.Loc = Read-Value 'Region for it' 'eastus' '^[a-z0-9]+$' 'Use a region name such as eastus or westeurope.' }
    if (-not (Get-AzLocation | Where-Object Location -EQ $script:State.Loc)) { Write-Fail "'$($script:State.Loc)' is not an Azure region. List them: Get-AzLocation | Select Location"; return $false }
    if (-not (Confirm-Change "create the resource group $($script:State.RG) in $($script:State.Loc)")) { return $false }
    New-AzResourceGroup -Name $script:State.RG -Location $script:State.Loc -Tag @{ $script:TagKey = $script:TagValue } | Out-Null
    Write-Ok "Created resource group $($script:State.RG)"
    return $true
}
function Read-Workspace {
    $s = $script:State; $s.WSExists = $false; $s.WSRegion = ''; $s.WSId = ''
    if (-not $s.WS) { return }
    $w = Get-AzResource -ResourceGroupName $s.RG -Name $s.WS -ResourceType 'Microsoft.OperationalInsights/workspaces' -ErrorAction SilentlyContinue
    if ($w) { $s.WSExists = $true; $s.WSRegion = $w.Location; $s.WSId = $w.ResourceId }
}
function Select-Workspace {
    $s = $script:State
    if (-not $s.RG) { if (-not (Select-ResourceGroup -ExistingOnly)) { return $false } }
    Write-Heading 'Workspace'
    Write-Explain (Get-Text 'TT_workspaceMode')
    if (-not $s.WS -and $script:Interactive) {
        $items = @(Get-AzResource -ResourceGroupName $s.RG -ResourceType 'Microsoft.OperationalInsights/workspaces' -ErrorAction SilentlyContinue |
                ForEach-Object { [pscustomobject]@{ value = $_.Name; label = "$($_.Name) ($($_.Location))" } })
        $items += [pscustomobject]@{ value = '__new__'; label = 'Create a new workspace with Microsoft Sentinel' }
        $pick = Select-One 'Workspace' $items 1
        if ($pick -eq '__new__') { $s.CreateWS = $true; $s.WS = Read-Value 'Name of the new workspace' 'abstract-sentinel-ws' '^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$' 'Use 4 to 63 letters, digits or hyphens.' }
        else { $s.CreateWS = $false; $s.WS = $pick }
    }
    if (-not $s.WS -and $s.CreateWS) { $s.WS = 'abstract-sentinel-ws' }
    if (-not $s.WS) { Write-Fail 'No workspace: give -Workspace NAME (and -CreateWorkspace for a new one).'; return $false }
    Read-Workspace
    if ($s.WSExists) {
        $s.CreateWS = $false
        $on = Invoke-Arm GET "$($s.WSId)/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01"
        if ($on) { Write-Ok "Workspace $($s.WS) ($($s.WSRegion)), Microsoft Sentinel is on" }
        else { Write-Check "Workspace $($s.WS) has no Microsoft Sentinel. Turn it on in Microsoft Sentinel, Create, pick $($s.WS)." }
        return $true
    }
    if (-not $s.CreateWS) { Write-Fail "Workspace $($s.WS) is not in $($s.RG). Pick an existing one, or add -CreateWorkspace."; return $false }
    Write-Ok "A new workspace $($s.WS) will be created in $($s.Loc) by the full deployment, with Microsoft Sentinel on"
    return $true
}

# ---------------------------------------------------------------------------------------------------------------------
# 1. Prerequisites
# ---------------------------------------------------------------------------------------------------------------------
function Test-Prerequisite {
    Write-Heading 'Prerequisites'
    $ctx = Assert-Login
    Write-Ok "Signed in to Azure as $($ctx.Account.Id)"
    Select-Subscription
    Write-Ok ('PowerShell {0}, Az.Accounts {1}, Az.Resources {2}' -f $PSVersionTable.PSVersion, (Get-Module Az.Accounts).Version, (Get-Module Az.Resources).Version)
    $missing = $false
    foreach ($p in $script:Data.providers) {
        $prov = Get-AzResourceProvider -ProviderNamespace $p -ErrorAction SilentlyContinue | Select-Object -First 1
        $state = if ($prov) { $prov.RegistrationState } else { $null }
        if ($state -eq 'Registered') { Write-Ok "Resource provider $p is registered" }
        else {
            $missing = $true
            Write-Check "Resource provider $p is $(if ($state) { $state } else { 'NotRegistered' }). Register it: Register-AzResourceProvider -ProviderNamespace $p   (needs Contributor on the subscription)"
            if ($script:Interactive -and (Read-YesNo "Register $p now" $true)) { Register-AzResourceProvider -ProviderNamespace $p | Out-Null; Write-Ok "Registration of $p started (it can take a few minutes)" }
        }
    }
    $scope = if ($script:State.RG) { "/subscriptions/$($script:State.Sub)/resourceGroups/$($script:State.RG)" } else { "/subscriptions/$($script:State.Sub)" }
    try {
        $me = Get-AzADUser -SignedIn -ErrorAction Stop
        $roles = @(Get-AzRoleAssignment -ObjectId $me.Id -ExpandPrincipalGroups -ErrorAction Stop | Where-Object { $scope -like "$($_.Scope)*" } | ForEach-Object RoleDefinitionName | Sort-Object -Unique)
        if ('Owner' -in $roles) { Write-Ok "You hold Owner on ${scope}: enough for every option" }
        elseif ('Contributor' -in $roles -and 'User Access Administrator' -in $roles) { Write-Ok "You hold Contributor and User Access Administrator on $scope" }
        elseif ('Contributor' -in $roles) { Write-Check "You hold Contributor on $scope. Enough without the role grants; the Abstract app's role on the rule and the playbook roles need Owner or User Access Administrator." }
        else { Write-Check "No Owner or Contributor role found for you on $scope (roles: $($roles -join ', ')). Ask for Owner, or Contributor plus User Access Administrator, on the resource group." }
    } catch { Write-Check 'Could not read your roles (a guest or a service principal). You need Owner, or Contributor plus User Access Administrator, on the resource group.' }
    if ($missing) { Write-Check 'Some resource providers are not registered yet; deployments that use them fail until they are.' } else { Write-Ok 'Prerequisites checked' }
}

# ---------------------------------------------------------------------------------------------------------------------
# 3. Full deployment, and the template deployment every action uses
# ---------------------------------------------------------------------------------------------------------------------
function Read-Previous {
    $d = Get-AzResourceGroupDeployment -ResourceGroupName $script:State.RG -Name $script:Deployment -ErrorAction SilentlyContinue
    $script:State.Prev = if ($d) { $d.Parameters } else { $null }
}
function Get-Previous([string]$Name) {
    $p = $script:State.Prev
    if (-not $p -or -not $p.ContainsKey($Name)) { return $null }
    $v = $p[$Name].Value
    if ($v -is [Newtonsoft.Json.Linq.JToken]) { return ($v.ToString() | ConvertFrom-Json) }
    return $v
}
function Invoke-TemplateDeployment([string]$Path, [string]$Name, [string]$What, [hashtable]$Parameters) {
    $tpl = Get-TemplateSplat $Path
    $shown = @{}; foreach ($k in $Parameters.Keys) { $shown[$k] = if ($Parameters[$k] -is [securestring]) { '(hidden)' } else { $Parameters[$k] } }
    Write-MenuLog ("parameters for {0}: {1}" -f $Name, ($shown | ConvertTo-Json -Depth 10 -Compress))
    Write-Heading 'Preview (what-if)'
    Write-Explain 'Azure lists what the deployment would create or change. Nothing changes yet.'
    try {
        $wi = Get-AzResourceGroupDeploymentWhatIfResult -ResourceGroupName $script:State.RG -Name $Name @tpl -TemplateParameterObject $Parameters -ErrorAction Stop
        if ($wi.Error) { throw ($wi.Error | ConvertTo-Json -Depth 10 -Compress) }
        $wi.Changes | Group-Object ChangeType | ForEach-Object { Write-Say ('  {0}: {1}' -f $_.Name, $_.Count) }
    } catch {
        Write-MenuLog "what-if failed: $_"
        Write-Fail "Azure refused the preview: $($_.Exception.Message). Fix the value it names and run again."
        return $false
    }
    if ($WhatIfOnly) { Write-Ok 'Preview only (-WhatIfOnly): nothing changed'; return $true }
    if (-not (Confirm-Change $What)) { Write-Check 'Stopped. Nothing changed.'; return $false }
    Write-Heading 'Deploying'
    Write-Explain 'This takes a few minutes for a piece and up to about 25 for a full deployment on a new workspace.'
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        try {
            $r = New-AzResourceGroupDeployment -ResourceGroupName $script:State.RG -Name $Name @tpl -TemplateParameterObject $Parameters -SkipTemplateParameterPrompt -ErrorAction Stop
            Write-MenuLog ("deployment {0}: {1}" -f $Name, $r.ProvisioningState)
            if ($r.ProvisioningState -ne 'Succeeded') { throw "provisioning state $($r.ProvisioningState)" }
            Write-Ok "Deployment $Name succeeded"
            foreach ($k in 'workspaceName', 'dataCollectionEndpointUrl', 'dataCollectionRuleImmutableId', 'logStreamName', 'dataCollectionRuleName', 'workbookId') {
                if ($r.Outputs -and $r.Outputs.ContainsKey($k) -and $r.Outputs[$k].Value) { Write-Say ('  {0,-30} {1}' -f $k, $r.Outputs[$k].Value) }
            }
            return $true
        } catch {
            $msg = "$_"
            Write-MenuLog "deployment failed: $msg"
            if ($attempt -eq 1 -and $msg -match 'InvalidOutputTable') {
                Write-Check 'Microsoft Sentinel has not created its tables yet on this new workspace. Waiting 3 minutes, then deploying again (a rerun changes nothing that already succeeded).'
                Start-Sleep -Seconds 180; continue
            }
            Write-Fail "The deployment failed: $($_.Exception.Message) In the portal: $($script:State.RG), Deployments, $Name. Fix what it names and choose Rerun or update."
            if ($msg -match 'sending the request|token|expired|timed out') {
                Write-Check "That error is the connection to Azure, not the deployment: it may still be running. Open $($script:State.RG), Deployments, $Name, and sign in again (Connect-AzAccount) if it asks."
            }
            return $false
        }
    }
}

function Invoke-FullDeployment([bool]$Rerun = $false) {
    $s = $script:State
    Assert-Login | Out-Null
    if (-not (Select-ResourceGroup)) { return $false }
    if (-not (Select-Workspace)) { return $false }
    Read-Previous
    Write-Heading 'What to set up'
    Write-Explain (Get-Text 'TT_choice')
    $choice = $Choice
    if (-not $choice) {
        $def = 3; $dp = Get-Previous 'deployDataPlane'; $ct = Get-Previous 'deployContent'
        if ($null -ne $dp) { $def = if ($dp -and -not $ct) { 1 } elseif (-not $dp -and $ct) { 2 } else { 3 } }
        $choice = Select-One 'What to set up' @($script:Data.choices | ForEach-Object { [pscustomobject]@{ value = $_.value; label = $_.label } }) $def
    }
    $dpOn = $choice -ne 'content'; $ctOn = $choice -ne 'dataplane'
    $P = @{ deployDataPlane = $dpOn; deployContent = $ctOn; tags = @{ $script:TagKey = $script:TagValue }; workspaceName = $s.WS }
    if ($s.CreateWS) { $P.createWorkspace = $true; $P.location = $s.Loc } else { $P.createWorkspace = $false; $P.location = $s.WSRegion; $P.existingWorkspaceLocation = $s.WSRegion }
    $sum = [ordered]@{ 'Subscription' = $s.SubName; 'Resource group' = $s.RG; 'Workspace' = "$($s.WS) ($(if ($s.CreateWS) { "new, in $($s.Loc)" } else { 'existing' }))"; 'Sets up' = ($script:Data.choices | Where-Object value -EQ $choice).label }
    if ($dpOn) {
        Write-Heading 'The Abstract app'
        Write-Explain (Get-Text 'TT_principalIdManual')
        Write-Explain 'Leave it empty to skip the grant now; add it later by running this again.'
        $pid_ = if ($PrincipalId) { $PrincipalId } else { Read-Value "Object ID of the Abstract app's service principal" ([string](Get-Previous 'principalId')) '^$|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$' 'Paste a GUID, or leave it empty.' }
        if ($pid_) { $P.principalId = $pid_ }
        Write-Heading 'Vendor tables'
        Write-Explain (Get-Text 'TT_nativeVendors')
        $items = @($script:Data.vendors | ForEach-Object { [pscustomobject]@{ value = $_.option; label = "$($_.label)  -> $($_.tables)$(if ($_.familyOnly) { "  (own rule: family $($_.family))" })" } })
        $vs = if ($Vendors) { @($Vendors | ForEach-Object { $_ -split ',' } | Where-Object { $_ }) } else { Select-Many 'Vendors' $items @(Get-Previous 'nativeVendors') }
        foreach ($v in $vs) { if ($v -notin $script:Data.vendors.option) { Write-Fail "Unknown vendor '$v'. See -List vendors."; return $false } }
        Write-Heading 'Families with their own rule'
        Write-Explain (Get-Text 'TT_laneFamilies')
        $fitems = @($script:Data.families | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } })
        $fs = if ($Families) { @($Families | ForEach-Object { $_ -split ',' } | Where-Object { $_ }) } else { Select-Many 'Families' $fitems @(Get-Previous 'laneFamilies') }
        foreach ($v in $vs) { $row = $script:Data.vendors | Where-Object option -EQ $v; if ($row.familyOnly -and $row.family -notin $fs) { $fs += $row.family; Write-Ok "Added family $($row.family): a vendor you chose runs only on its family rule" } }
        foreach ($f in $fs) { if ($f -notin $script:Data.families.id) { Write-Fail "Unknown family '$f'. See -List families."; return $false } }
        $fs = @($script:Data.families.id | Where-Object { $_ -in $fs })
        Write-Heading 'Store each event once'
        Write-Explain (Get-Text 'TT_excludeAsimFromAbstractTable')
        $once = if ($StoreOnce) { $true } else { Read-YesNo 'Store each event once' ([bool](Get-Previous 'excludeAsimFromAbstractTable')) }
        Write-Heading "Microsoft's ASIM tables"
        Write-Explain "With ASIM on, each event that maps to a schema is also written to that schema's ASim table, where Microsoft's normalised content reads it."
        $schemas = @()
        if ($Asim) { $schemas = @($Asim | ForEach-Object { $_ -split ',' } | Where-Object { $_ -and $_ -ne 'none' }) }
        elseif (Read-YesNo 'Write the ASIM tables' ([bool](Get-Previous 'enableAsim'))) { $schemas = Select-Many 'ASIM schemas' @($script:Data.asim | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @('all') }
        Write-Heading 'Data lake'
        Write-Explain 'Chosen event categories go to an Auxiliary-plan table instead: lower cost, kept longer, searched less.'
        $lake = $LakeTable
        if (-not $lake -and $script:Interactive -and (Read-YesNo 'Send some categories to a lake table' $false)) { $lake = Read-Value 'Lake table name (ends in _CL)' 'AbstractLake_CL' '^[A-Za-z][A-Za-z0-9_]{0,40}_CL$' 'Use letters, digits and _, ending in _CL.' }
        $cats = @()
        if ($lake) {
            $cats = if ($LakeCategories) { @($LakeCategories | ForEach-Object { $_ -split ',' } | Where-Object { $_ }) } else { Select-Many 'Categories for the lake' @($script:Data.lake | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @('network') }
            if (-not $cats) { Write-Fail 'A lake table needs at least one category.'; return $false }
        }
        Write-Heading 'Microsoft Content hub solutions'
        Write-Explain (Get-Text 'TT_installContentHubSolutions')
        $hub = if ($ContentHub) { $true } elseif ($vs) { Read-YesNo 'Install the Content hub solutions for the vendors you chose' $false } else { $false }
        $P.nativeVendors = @($vs); $P.laneFamilies = @($fs); $P.excludeAsimFromAbstractTable = [bool]$once
        if ($schemas.Count -eq 0) { $P.enableAsim = $false } elseif ($schemas -contains 'all' -or $schemas.Count -eq $script:Data.asim.Count) { $P.enableAsim = $true; $P.asimSchemas = @('*') } else { $P.enableAsim = $true; $P.asimSchemas = @($schemas) }
        if ($lake) { $P.lakeTableName = $lake; $P.lakeCategories = @($cats) }
        if ($hub) { $P.installContentHubSolutions = $true }
        $sum['Vendors'] = if ($vs) { $vs -join ',' } else { 'none' }; $sum['Family rules'] = if ($fs) { $fs -join ',' } else { 'none' }
        $sum['Store once'] = $once; $sum['ASIM'] = if ($schemas) { $schemas -join ',' } else { 'none' }; $sum['Lake'] = if ($lake) { "$lake ($($cats -join ','))" } else { 'none' }; $sum['Content hub'] = $hub
    }
    if ($ctOn) {
        Write-Heading 'Content'
        Write-Explain 'The Abstract content: the data connector page, the ASim_AbstractEvent parser, six analytics rules (installed off), four hunting queries, the workbook and an automation rule.'
        $citems = @(
            [pscustomobject]@{ value = 'connector'; label = 'Data connector page'; p = 'deployDataConnectors' }
            [pscustomobject]@{ value = 'parsers'; label = 'Parser ASim_AbstractEvent'; p = 'deployParsers' }
            [pscustomobject]@{ value = 'analytics-rules'; label = 'Analytics rules (installed off)'; p = 'deployAnalyticsRules' }
            [pscustomobject]@{ value = 'hunting-queries'; label = 'Hunting queries'; p = 'deployHuntingQueries' }
            [pscustomobject]@{ value = 'workbooks'; label = 'Workbook'; p = 'deployWorkbooks' }
            [pscustomobject]@{ value = 'automation-rules'; label = 'Automation rule (installed off)'; p = 'deployAutomationRules' })
        $cs = if ($Content) { @($Content | ForEach-Object { $_ -split ',' } | Where-Object { $_ }) } else { Select-Many 'Content to install' $citems @('all') }
        if ($cs -contains 'all') { $cs = @($citems.value) }
        foreach ($c in $citems) { $P[$c.p] = $c.value -in $cs }
        Write-Heading 'Playbooks'
        Write-Explain 'Three Logic Apps (Enrich incident, ASTRO Verdict, Tune at source) that call the Abstract API. They need the Abstract API key on their Abstract connection and your vendor account ID; both can be added later.'
        $pb = if ($Playbooks) { $Playbooks -eq 'yes' } else { Read-YesNo 'Install the playbooks' $true }
        $P.deployPlaybooks = [bool]$pb
        if ($pb) {
            $va = if ($VendorAccount) { $VendorAccount } else { Read-Value 'Abstract vendor account ID (empty to set later)' ([string](Get-Previous 'abstractVendorAccountId')) '^[A-Za-z0-9_-]{0,64}$' 'Letters, digits, - and _ only.' }
            if ($va) { $P.abstractVendorAccountId = $va }
        }
        $sum['Content'] = $cs -join ','; $sum['Playbooks'] = $pb
    }
    Write-Heading 'Summary'
    foreach ($k in $sum.Keys) { Write-Say ('  {0,-15}{1}' -f $k, $sum[$k]) }
    return (Invoke-TemplateDeployment 'azure-destination-sentinel-solution/azuredeploy.json' $script:Deployment "the full deployment into $($s.RG)" $P)
}

# ---------------------------------------------------------------------------------------------------------------------
# 4. One piece
# ---------------------------------------------------------------------------------------------------------------------
function Invoke-PieceDeployment {
    $s = $script:State
    Assert-Login | Out-Null
    if (-not (Select-ResourceGroup)) { return $false }
    $id = $Piece
    if (-not $id) {
        Write-Heading 'Deploy one piece'
        Write-Explain 'Each piece is a small template of its own, the same item the full deployment would install.'
        $g = Select-One 'Kind of piece' @($script:Data.groups | ForEach-Object { [pscustomobject]@{ value = $_.id; label = $_.label } }) 1
        $id = Select-One 'Piece' @($script:Data.pieces | Where-Object group -EQ $g | ForEach-Object { [pscustomobject]@{ value = $_.id; label = $_.label } }) 1
    }
    $pc = $script:Data.pieces | Where-Object id -EQ $id
    if (-not $pc) { Write-Fail "Unknown piece '$id'. See -List pieces."; return $false }
    if ($pc.id -eq 'discovery') { return (Invoke-Discovery) }
    Write-Heading $pc.label
    Write-Explain $pc.what
    Write-Explain "Needs: $($pc.needs)"
    if ($pc.group -in 'vendor', 'family', 'rule', 'hunting', 'content', 'playbook', 'hub') {
        if (-not $s.WS) { if (-not (Select-Workspace)) { return $false } }
        Read-Workspace
        if (-not $s.WSExists) { Write-Fail "Workspace $($s.WS) is not in $($s.RG) yet. Run the full deployment first (Azure resources), or pick an existing workspace."; return $false }
    }
    Read-Previous
    $P = @{}
    foreach ($prm in $pc.params) {
        $n = $prm.name; $val = $null
        switch ($n) {
            { $_ -in 'workspace', 'workspaceName' } { $val = $s.WS }
            { $_ -in 'location', 'workspaceLocation' } { if ($s.WSRegion) { $val = $s.WSRegion } }
            { $_ -in 'parserNativeVendors', 'enabledNativeVendors', 'parserReadsAsim' } {
                # what the last full deployment gave its content, so the queries read the same tables
                $cd = Get-AzResourceGroupDeployment -ResourceGroupName $s.RG -Name 'abstract-sentinel-content' -ErrorAction SilentlyContinue
                if ($cd -and $cd.Parameters.ContainsKey($_)) { $v = $cd.Parameters[$_].Value; $val = if ($v -is [Newtonsoft.Json.Linq.JToken]) { $v.ToString() | ConvertFrom-Json -NoEnumerate } else { $v } }
            }
            'principalId' { $val = if ($PrincipalId) { $PrincipalId } else { [string](Get-Previous 'principalId') } }
            'abstractVendorAccountId' { $val = if ($VendorAccount) { $VendorAccount } else { [string](Get-Previous 'abstractVendorAccountId') } }
            'tags' { $val = @{ $script:TagKey = $script:TagValue } }
        }
        if ($PieceParameters.ContainsKey($n)) {
            $val = $PieceParameters[$n]
            if ($prm.type -eq 'bool' -and $val -is [string]) { $val = $val -eq 'true' }
        } elseif ($n -in $pc.inputs -and $n -notin 'workspace', 'workspaceName') {
            Write-Explain $prm.description
            switch ($prm.type) {
                'bool' { $val = Read-YesNo $n ($prm.default -eq 'true') }
                'securestring' { $sec = Read-Secret $n; if ($sec -and $sec.Length) { $val = $sec } }
                default { $d = if ($val) { [string]$val } else { $prm.default }; $val = Read-Value $n $d '^[^"\\]*$' 'Quotes and backslashes are not allowed.' }
            }
        }
        if ($null -ne $val -and -not ($val -is [string] -and $val -eq '')) { $P[$n] = $val }
    }
    if ($pc.group -in 'vendor', 'family') {
        $dce = if ($P.ContainsKey('dataCollectionEndpointName')) { $P.dataCollectionEndpointName } else { 'abstract-dce' }
        $rn = if ($P.ContainsKey('name')) { $P.name } else { ($pc.params | Where-Object name -EQ 'name').default }
        if (-not (Get-AzResource -ResourceGroupName $s.RG -Name $dce -ResourceType 'Microsoft.Insights/dataCollectionEndpoints' -ErrorAction SilentlyContinue)) {
            Write-Fail "No Data Collection Endpoint $dce in $($s.RG). Run the full deployment (Azure resources) first, or give the endpoint's name."; return $false
        }
        $r = Get-AzResource -ResourceGroupName $s.RG -Name $rn -ResourceType 'Microsoft.Insights/dataCollectionRules' -ErrorAction SilentlyContinue
        if ($r -and -not ($r.Tags -and $r.Tags.ContainsKey('abstract-lane-family'))) {
            Write-Fail "A rule named $rn exists and was not made by Abstract: deploying would replace its dataflows. Choose another name with -PieceParameters @{ name = '...' }."; return $false
        }
    }
    return (Invoke-TemplateDeployment $pc.template $pc.deployment "deploy $($pc.label) into $($s.RG)" $P)
}

# ---------------------------------------------------------------------------------------------------------------------
# 5. The Abstract settings (what get-abstract-settings.sh writes, from PowerShell)
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbstractRule {
    @(Get-AzResource -ResourceGroupName $script:State.RG -ResourceType 'Microsoft.Insights/dataCollectionRules' -ErrorAction SilentlyContinue |
            Where-Object { ($_.Tags -and $_.Tags.ContainsKey('abstract-main-rule')) -or $_.Name -like 'abstract-dcr*' })
}
function Show-Setting {
    $s = $script:State
    $ctx = Assert-Login
    if (-not (Select-ResourceGroup -ExistingOnly)) { return $false }
    Write-Heading 'The Abstract settings'
    Write-Explain 'Every value the Abstract Azure Sentinel Destination needs, one set per Data Collection Rule, with where each one is in the portal. It only reads Azure.'
    $rules = Get-AbstractRule
    if (-not $rules) { Write-Fail "No Abstract Data Collection Rule in $($s.RG). Run the full deployment first."; return $false }
    $dce = Get-AzResource -ResourceGroupName $s.RG -ResourceType 'Microsoft.Insights/dataCollectionEndpoints' -ErrorAction SilentlyContinue | Where-Object Name -Like 'abstract*' | Select-Object -First 1
    $endpoint = (Invoke-Arm GET "$($dce.ResourceId)?api-version=2024-03-11").properties.logsIngestion.endpoint
    $cid = $ClientId; $app = $AppName
    if (-not $cid -and -not $app) {
        $d = Get-AzResourceGroupDeployment -ResourceGroupName $s.RG -Name $script:Deployment -ErrorAction SilentlyContinue
        if ($d -and $d.Outputs -and $d.Outputs.ContainsKey('abstractAppClientId')) { $cid = [string]$d.Outputs.abstractAppClientId.Value }
        if (-not $cid) {
            Write-Explain 'The Entra app Abstract signs in as: its display name, or its Application (client) ID.'
            $a = Read-Value 'App name or client ID' 'Abstract-Sentinel-App' '^[^"\\]+$' 'Type a name or a client ID.'
            if ($a -match '^[0-9a-fA-F-]{36}$') { $cid = $a } else { $app = $a }
        }
    }
    if (-not $cid) {
        $apps = @(Get-AzADApplication -DisplayName $app -ErrorAction SilentlyContinue)
        if ($apps.Count -ne 1) { Write-Fail "$($apps.Count) Entra apps are named '$app'; give -ClientId instead."; return $false }
        $cid = $apps[0].AppId
    } elseif (-not $app) {
        $appObj = Get-AzADApplication -ApplicationId $cid -ErrorAction SilentlyContinue | Select-Object -First 1
        $app = if ($appObj) { $appObj.DisplayName } else { $cid }
    }
    $tenant = $ctx.Tenant.Id
    $records = @(); $i = 0
    foreach ($r in $rules) {
        $i++
        $rd = Invoke-Arm GET "$($r.ResourceId)?api-version=2024-03-11"
        $streams = @($rd.properties.streamDeclarations.PSObject.Properties.Name)
        $fam = if ($r.Tags -and $r.Tags.ContainsKey('abstract-lane-family')) { $r.Tags['abstract-lane-family'] } else { '' }
        $for = if ($fam) { "Family $fam" } else { "Rule $($r.Name)" }
        $rows = @(
            @('Authentication', 'Client ID', 'client_id', $cid, "Microsoft Entra admin center > App registrations > $app > Overview > Application (client) ID")
            @('Authentication', 'Client Secret Value', 'client_secret', '(not written to this file: see where to find it)', "Microsoft Entra admin center > App registrations > $app > Certificates & secrets > Client secrets > Value. Azure shows it only when it is created.")
            @('Authentication', 'Application Tenant ID', 'tenant_id', $tenant, 'Microsoft Entra admin center > Overview > Tenant ID')
            @('Azure Monitor Details', 'Data Collection Rule ID', 'data_collection_rule_id', $rd.properties.immutableId, "Azure portal > Monitor > Data Collection Rules > $($r.Name) > Overview > JSON View > immutableId")
            @('Azure Monitor Details', 'Data Collection Endpoint', 'data_collection_endpoint', $endpoint, "Azure portal > Monitor > Data Collection Endpoints > $($dce.Name) > Overview > Logs Ingestion")
            @('Azure Monitor Details', 'Log Stream Name', 'log_stream_name', ($streams -join ' | '), "Azure portal > Monitor > Data Collection Rules > $($r.Name) > Overview > JSON View > streamDeclarations"))
        Write-Host ''; Write-Host "Destination ${i}: $for"
        foreach ($row in $rows) {
            Write-Host ('  {0,-26} {1}' -f $row[1], $row[3])
            $records += [pscustomobject]@{ destination = $i; destination_for = $for; abstract_step = $row[0]; abstract_field = $row[1]; abstract_key = $row[2]; value = $row[3]; where_in_azure_portal = $row[4] }
        }
    }
    New-Item -ItemType Directory -Force -Path $OutputFolder | Out-Null
    $base = Join-Path $OutputFolder 'abstract-sentinel-settings'
    $records | Export-Csv -Path "$base.csv" -NoTypeInformation
    @{ integration = 'Azure Sentinel Destination'; where_in_abstract = 'Pipelines > Integrations > Available > Azure Sentinel Destination'; destinations = $rules.Count; fields = $records } |
        ConvertTo-Json -Depth 5 | Set-Content -Path "$base.json"
    Write-Ok "Wrote $base.csv and $base.json ($($rules.Count) destination(s)). Enter each set in Abstract: Pipelines, Integrations, Available, Azure Sentinel Destination."
    return $true
}

# ---------------------------------------------------------------------------------------------------------------------
# 6. Check it worked
# ---------------------------------------------------------------------------------------------------------------------
function Invoke-LogQuery([string]$Query) {
    $r = Invoke-Arm POST "$($script:State.WSId)/api/query?api-version=2020-08-01" @{ query = $Query }
    # the answer names its keys Tables and Rows; a refused query (a table that does not exist yet) has none
    $rows = [System.Collections.Generic.List[object]]::new()
    if ($r -and $r.PSObject.Properties['Tables']) {
        foreach ($tb in $r.Tables) { if ($tb.PSObject.Properties['Rows']) { foreach ($row in $tb.Rows) { $rows.Add($row) } }; break }
    }
    return [pscustomobject]@{ Rows = $rows; Count = $rows.Count }   # a wrapper, so one row is never unrolled into its values
}
function Test-Worked {
    $s = $script:State
    Assert-Login | Out-Null
    if (-not (Select-ResourceGroup -ExistingOnly)) { return $false }
    if (-not $s.WS) { if (-not (Select-Workspace)) { return $false } }
    Read-Workspace
    if (-not $s.WSExists) { Write-Fail "Workspace $($s.WS) is not in $($s.RG)."; return $false }
    $problems = $false
    Write-Heading 'Data Collection Rules'
    $tables = [System.Collections.Generic.List[string]]::new(); $tables.Add('AbstractEventLogs_CL')
    foreach ($r in Get-AbstractRule) {
        $rd = Invoke-Arm GET "$($r.ResourceId)?api-version=2024-03-11"
        $streams = @($rd.properties.dataFlows | ForEach-Object outputStream | Sort-Object -Unique)
        if ($rd.properties.provisioningState -eq 'Succeeded') { Write-Ok "Rule $($r.Name): Succeeded, writes $($streams -join ' ')" }
        else { Write-Check "Rule $($r.Name): $($rd.properties.provisioningState). Open it in Monitor, Data Collection Rules, and redeploy."; $problems = $true }
        foreach ($st in $streams) { $t = $st -replace '^(Custom|Microsoft)-', ''; if (-not $tables.Contains($t)) { $tables.Add($t) } }
    }
    Write-Heading 'Tables receiving data (last 24 hours)'
    Write-Explain 'A table with no rows is not proof that nothing was sent: new data takes a few minutes to show, and Abstract sends only the sources you routed to this destination.'
    foreach ($t in $tables) {
        $q = "$t | where TimeGenerated > ago(24h) | summarize Rows=count(), Last=max(TimeGenerated)"
        $res = Invoke-LogQuery $q
        if (-not $res.Count) { $res = Invoke-LogQuery $q }   # one retry: an empty answer can be transient
        if ($res.Count -and [long]$res.Rows[0][0] -gt 0) { Write-Ok ("{0}: {1} rows, last {2}" -f $t, $res.Rows[0][0], $res.Rows[0][1]) }
        else { Write-Check "${t}: no rows in 24 hours (or the table does not exist yet). Check Abstract routes a source to this destination." }
    }
    Write-Heading 'Ingestion errors'
    $err = Invoke-LogQuery 'DCRLogErrors | where TimeGenerated > ago(24h) | summarize Errors=count() by InputStreamId, OperationName | take 10'
    if (-not $err.Count) { Write-Ok 'No rows in DCRLogErrors in 24 hours' } else { Write-Check 'DCRLogErrors has rows (stream, operation, count):'; $err.Rows | ForEach-Object { Write-Say ('      ' + ($_ -join '  ')) }; $problems = $true }
    Write-Heading 'Analytics rules'
    $ar = Invoke-Arm GET "$($s.WSId)/providers/Microsoft.SecurityInsights/alertRules?api-version=2024-03-01"
    $mine = @($ar.value | Where-Object { $_.properties.PSObject.Properties.Name -contains 'displayName' -and $_.properties.displayName -like 'Abstract Security*' })
    if (-not $mine) { Write-Check "No Abstract analytics rule in $($s.WS). Install the content (full deployment, or a rule piece)." }
    foreach ($x in $mine) { if ($x.properties.enabled) { Write-Ok "$($x.properties.displayName): on" } else { Write-Check "$($x.properties.displayName): installed off. Turn it on in Microsoft Sentinel, Analytics, when you have reviewed it." } }
    if ($problems) { Write-Check 'Checks done; see the lines marked CHECK.' } else { Write-Ok 'Checks done' }
    return $true
}

# ---------------------------------------------------------------------------------------------------------------------
# 8. Remove what this installer created
# ---------------------------------------------------------------------------------------------------------------------
function Remove-Created {
    $s = $script:State
    Assert-Login | Out-Null
    if (-not (Select-ResourceGroup -ExistingOnly)) { return $false }
    Write-Heading 'Remove'
    Write-Explain 'Removes only what this installer made: the content it installs, Data Collection Rules tagged as Abstract''s, the endpoint and resources it tagged, and the workspace or resource group only when this installer created them. It lists everything first.'
    $what = @($Remove | ForEach-Object { $_ -split ',' } | Where-Object { $_ })
    if (-not $what) {
        $what = Select-Many 'What to remove' @(
            [pscustomobject]@{ value = 'content'; label = 'The Abstract content in the workspace (rules, hunting queries, parser, workbook, connector page, playbooks)' }
            [pscustomobject]@{ value = 'rules'; label = 'Abstract Data Collection Rules (the main rule, family rules and vendor rules)' }
            [pscustomobject]@{ value = 'endpoint'; label = 'Resources this installer tagged (endpoint, playbook connections, identities)' }
            [pscustomobject]@{ value = 'workspace'; label = 'The workspace, only if this installer created it' }
            [pscustomobject]@{ value = 'resource-group'; label = 'The whole resource group, only if this installer created it' }) @('content', 'rules')
    }
    if (-not $what) { Write-Check 'Nothing chosen. Nothing removed.'; return $true }
    if (-not $s.WS) { $s.WS = (Get-AzResource -ResourceGroupName $s.RG -ResourceType 'Microsoft.OperationalInsights/workspaces' -ErrorAction SilentlyContinue | Select-Object -First 1).Name }
    Read-Workspace
    if ('resource-group' -in $what) {
        $g = Get-AzResourceGroup -Name $s.RG -ErrorAction SilentlyContinue
        if ($g -and $g.Tags -and $g.Tags[$script:TagKey] -eq $script:TagValue) {
            Write-Say "  The resource group $($s.RG) and everything in it:"
            Get-AzResource -ResourceGroupName $s.RG | ForEach-Object { Write-Say "    $($_.ResourceType) $($_.Name)" }
            if (-not (Confirm-Change "delete the resource group $($s.RG) and everything in it")) { Write-Check 'Nothing removed.'; return $false }
            Remove-AzResourceGroup -Name $s.RG -Force | Out-Null
            Write-Ok "Deleted resource group $($s.RG)"; return $true
        }
        Write-Check "Resource group $($s.RG) was not created by this installer; it stays."
    }
    $paths = [System.Collections.Generic.List[string]]::new(); $ids = [System.Collections.Generic.List[string]]::new()
    if ('content' -in $what -and $s.WSExists) {
        foreach ($c in $script:Data.contentIds) { $paths.Add("$($s.WSId)/$($c.path)?api-version=$($c.api)") }
        Get-AzResource -ResourceGroupName $s.RG -ErrorAction SilentlyContinue | Where-Object {
            ($_.ResourceType -eq 'Microsoft.Logic/workflows' -and $_.Name -like 'Abstract-*') -or
            ($_.ResourceType -eq 'Microsoft.Web/connections' -and ($_.Name -like 'abstractsecurity-*' -or $_.Name -like 'azuresentinel-Abstract-*')) -or
            ($_.ResourceType -eq 'Microsoft.Web/customApis' -and $_.Name -eq 'Abstract-Security-API') } | ForEach-Object { $ids.Add($_.ResourceId) }
        $wb = Invoke-Arm GET "/subscriptions/$($s.Sub)/resourceGroups/$($s.RG)/providers/Microsoft.Insights/workbooks?api-version=2023-06-01&category=sentinel"
        if ($wb) { $wb.value | Where-Object { $_.properties.displayName -eq 'Abstract Security for Microsoft Sentinel' } | ForEach-Object { $ids.Add($_.id) } }
    }
    if ('rules' -in $what) {
        Get-AzResource -ResourceGroupName $s.RG -ResourceType 'Microsoft.Insights/dataCollectionRules' -ErrorAction SilentlyContinue |
            Where-Object { $_.Tags -and ($_.Tags.ContainsKey('abstract-main-rule') -or $_.Tags[$script:TagKey] -eq $script:TagValue) } | ForEach-Object { $ids.Add($_.ResourceId) }
    }
    if ('endpoint' -in $what) {
        Get-AzResource -ResourceGroupName $s.RG -TagName $script:TagKey -TagValue $script:TagValue -ErrorAction SilentlyContinue |
            Where-Object { $_.ResourceType -notin 'Microsoft.OperationalInsights/workspaces', 'Microsoft.Insights/dataCollectionRules' } | ForEach-Object { $ids.Add($_.ResourceId) }
    }
    if ('workspace' -in $what -and $s.WSExists) {
        $w = Get-AzResource -ResourceId $s.WSId
        if ($w.Tags -and $w.Tags[$script:TagKey] -eq $script:TagValue) { $ids.Add($s.WSId) } else { Write-Check "Workspace $($s.WS) was not created by this installer; it stays." }
    }
    $here = @($paths | Where-Object { $null -ne (Invoke-Arm GET $_) })
    # a custom connector can be deleted only after its connections, and connections after the playbooks that use them
    $rank = { param($id) if ($id -match '/Microsoft.Logic/workflows/') { 0 } elseif ($id -match '/Microsoft.Web/connections/') { 1 } elseif ($id -match '/Microsoft.Web/customApis/') { 2 } else { 3 } }
    $present = @($ids | Select-Object -Unique | Sort-Object { & $rank $_ } | Where-Object { Get-AzResource -ResourceId $_ -ErrorAction SilentlyContinue })
    $n = $here.Count + $present.Count
    if (-not $n) { Write-Ok 'Nothing of that kind is here. Nothing to remove.'; return $true }
    Write-Say '  These will be deleted:'
    $here | ForEach-Object { Write-Say ('    ' + (($_ -split '\?')[0] -replace '^.*/workspaces/', '')) }
    $present | ForEach-Object { Write-Say ('    ' + ($_ -replace '^/subscriptions/[^/]+/resourceGroups/', '')) }
    if (-not (Confirm-Change "delete $n item(s) in $($s.RG)")) { Write-Check 'Nothing removed.'; return $false }
    $failed = $false
    foreach ($p in $here) { $r = Invoke-AzRestMethod -Method DELETE -Path $p; Write-MenuLog "rest DELETE $p -> $($r.StatusCode)"; if ($r.StatusCode -ge 300) { $failed = $true; Write-Fail "Could not delete $(($p -split '\?')[0])" } }
    foreach ($id in $present) { try { Remove-AzResource -ResourceId $id -Force -ErrorAction Stop | Out-Null; Write-MenuLog "removed $id" } catch { $failed = $true; Write-Fail "Could not delete ${id}: $($_.Exception.Message)" } }
    if ($failed) { return $false }
    Write-Ok "Removed $n item(s)"; return $true
}

# ---------------------------------------------------------------------------------------------------------------------
# 9. Sentinel Discovery
# ---------------------------------------------------------------------------------------------------------------------
function Invoke-Discovery {
    $menu = Join-Path $PSScriptRoot '../../azure-destination-sentinel-discovery/scripts/abstract-discovery-menu.ps1'
    if (-not (Test-Path $menu)) { $menu = Join-Path ([IO.Path]::GetTempPath()) 'abstract-discovery-menu.ps1'; Get-RemoteFile 'azure-destination-sentinel-discovery/scripts/abstract-discovery-menu.ps1' $menu }
    $a = @{ LogFile = "$($script:Log).discovery.log" }
    if ($script:State.RG) { $a.WorkspaceGroup = $script:State.RG }
    if ($script:State.WS) { $a.Workspace = $script:State.WS }
    if (-not $script:Interactive) { $a.NonInteractive = $true }
    if ($Yes) { $a.Yes = $true }
    if (-not $script:IsUrl) { $a.TemplateBase = $TemplateBase }
    & $menu @a
    return ($LASTEXITCODE -eq 0 -or $null -eq $LASTEXITCODE)
}

# ---------------------------------------------------------------------------------------------------------------------
# The menu
# ---------------------------------------------------------------------------------------------------------------------
function Invoke-Action([string]$Name) {
    switch ($Name) {
        'prereqs' { Test-Prerequisite; return $true }
        'workspace' { Assert-Login | Out-Null; Select-Subscription; if (Select-ResourceGroup) { return (Select-Workspace) }; return $false }
        'deploy' { return (Invoke-FullDeployment $false) }
        'piece' { return (Invoke-PieceDeployment) }
        'settings' { return (Show-Setting) }
        'check' { return (Test-Worked) }
        'update' { return (Invoke-FullDeployment $true) }
        'remove' { return (Remove-Created) }
        'discovery' { return (Invoke-Discovery) }
    }
}

Show-Banner
Write-MenuLog "start: base=$TemplateBase interactive=$($script:Interactive) yes=$Yes action=$(if ($Action) { $Action } else { 'menu' })"
if ($Action) {
    try { $ok = Invoke-Action $Action } catch { Write-Fail "$($_.Exception.Message)"; Write-MenuLog ($_ | Out-String); exit 1 }
    Write-MenuLog "end: $ok"
    exit $(if ($ok -eq $false) { 1 } else { 0 })
}
if (-not $script:Interactive) { Write-Fail '-NonInteractive needs -Action.'; exit 2 }
while ($true) {
    Write-Host ''
    Write-Host ("{0}What would you like to do?{1}  {2}{3}{4}{1}" -f $script:C.Bold, $script:C.Off, $script:C.Dim, $(if ($script:State.RG) { "resource group $($script:State.RG)" }), $(if ($script:State.WS) { ", workspace $($script:State.WS)" }))
    @('   1. Check prerequisites (sign-in, subscription, permissions, resource providers)'
        '   2. Choose or create the resource group and workspace'
        '   3. Full deployment (the same choices as the portal form)'
        '   4. Deploy one piece (a vendor or family rule, a rule, a hunting query, the workbook, a playbook, Content hub, the Abstract destination)'
        '   5. Print the Abstract settings'
        '   6. Check it worked (tables receiving data, rule health, analytics rules)'
        '   7. Rerun or update the full deployment'
        '   8. Remove what this installer created'
        '   9. Run Sentinel Discovery (inventory of a workspace)'
        '   0. Quit') | ForEach-Object { Write-Host $_ }
    $c = Read-Value 'Choose' '1' '^[0-9]$' 'Type a number from 0 to 9.'
    if ($c -eq '0') { Write-MenuLog 'end: quit'; exit 0 }
    $map = @{ '1' = 'prereqs'; '2' = 'workspace'; '3' = 'deploy'; '4' = 'piece'; '5' = 'settings'; '6' = 'check'; '7' = 'update'; '8' = 'remove'; '9' = 'discovery' }
    try { $null = Invoke-Action $map[$c] } catch { Write-Fail "$($_.Exception.Message)"; Write-MenuLog ($_ | Out-String) }
    $Choice = ''; $Piece = ''; $Remove = @()
}
