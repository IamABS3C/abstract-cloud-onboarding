
# =====================================================================================================================
# The command line and the menu. Both call the same functions: every menu choice has a command, and every command has a
# menu choice. Exit codes: 0 done, 1 a step failed, 2 bad arguments, 4 not signed in or a prerequisite missing,
# 5 stopped before a change (no --yes).
# =====================================================================================================================
$script:Help = @'
abstract-sentinel: Abstract Security for Microsoft Sentinel, from one menu or one command.

  abstract-sentinel                                  the menu
  abstract-sentinel <section> <action> [--items a,b] [options]
  abstract-sentinel deploy|remove|status --items a,b [options]

Sections and actions
  setup      status | install [--items name,...]       PowerShell modules, az extensions, resource providers, your roles
  settings   new | show | save | export-arm | import-arm [--file F] [--out F]
  identity   status | install | remove [--items app,managed-identity]
  workspace  status | install | remove [--items resource-group,workspace,sentinel]
  intake     status | install | update | remove [--items intake,vendor-okta,family-csl,data-connector,solution,...]
  content    status | install | update | remove [--items content,parser,workbook,rules,hunting,hub,...]
  playbooks  status | install | update | remove | test [--items keyvault,playbook-connector,playbooks,automation-rules] [--playbook NAME]
  abstract   status | install | remove | fields [--items abstract-key,abstract-key-new,destination]
  discovery  status | inventory | assessment | compare | export | install | remove [--items discovery-azure,inventory-workbook]
  diagnose   reads every part and reports what is installed, data flowing, errors, rule health and playbook runs
  reports    lists the run records in the report folder
  update     [--check]                                 checks the manifest and offers the new version
  list       items | sections | vendors | families     what can be installed
  version | help

Options
  --settings FILE          the settings file (JSON, no secrets). Default ./abstract-sentinel.settings.json when it exists
  --engine cli|az          Azure CLI (default) or Az PowerShell; both deploy the same templates
  --yes                    confirm every change (after its preview)
  --what-if                preview only: run Azure what-if and stop before any change
  --non-interactive        never ask; take defaults; a change without --yes stops with exit code 5
  --no-color               plain text                 --no-update-check   do not check for a new version
  --report-dir DIR         where the log, JSON record and HTML summary go (default ./abstract-sentinel-reports)
  --base URL|DIR           where the manifest and templates come from (default: where this tool was installed from)
  --subscription ID  --resource-group NAME  --workspace NAME  --location REGION  --create-workspace
  --choice dataplane|content|dataplane-content|everything   --vendors a,b  --families a,b  --asim all|a,b  --store-once
  --lake-table NAME_CL  --lake-categories a,b  --content-hub  --vendor-account ID  --destination-name NAME  --inactive
  --app-name NAME  --client-id GUID  --principal-id GUID  --key-vault NAME  --playbook NAME  --days N  --key-days N
  --param ITEM.NAME=VALUE  a template parameter for one item (repeatable)

Examples
  abstract-sentinel deploy --items rules,workbook --settings ./x.json --yes
  abstract-sentinel intake install --items intake --what-if
  abstract-sentinel playbooks test --playbook Abstract-Enrich-Incident --yes
  abstract-sentinel diagnose --non-interactive
'@

$script:ValueFlags = @('settings', 'engine', 'report-dir', 'base', 'subscription', 'resource-group', 'workspace', 'location', 'choice', 'vendors', 'families',
    'asim', 'lake-table', 'lake-categories', 'vendor-account', 'destination-name', 'app-name', 'client-id', 'principal-id', 'key-vault', 'playbook', 'days',
    'param', 'items', 'file', 'out', 'action', 'piece', 'content', 'playbooks', 'remove', 'list', 'template-base', 'log', 'run-in', 'workspace-group',
    'subscription-reader', 'output-folder', 'key-days', 'log-file', 'piece-parameters', 'legacy-menu')
$script:SwitchFlags = @('yes', 'what-if', 'non-interactive', 'no-color', 'no-update-check', 'create-workspace', 'store-once', 'content-hub', 'inactive', 'check', 'what-if-only', 'help')

function ConvertFrom-AbsArgs {
    # GNU-style arguments into {Command, Action, Flags (hashtable), Params (list)}. Also takes -Name value (PowerShell style).
    [CmdletBinding()]
    param([string[]]$Arguments)
    $pos = [System.Collections.Generic.List[string]]::new()
    $flags = @{}; $params = [System.Collections.Generic.List[string]]::new()
    for ($i = 0; $i -lt $Arguments.Count; $i++) {
        $a = [string]$Arguments[$i]
        if ($a -match '^--?([A-Za-z][A-Za-z0-9-]*)(=(.*))?$') {
            $n = ($Matches[1] -creplace '([a-z])([A-Z])', '$1-$2').ToLowerInvariant()
            $inline = if ($Matches[2]) { $Matches[3] } else { $null }
            if ($n -in $script:SwitchFlags) { $flags[$n] = $true; continue }
            if ($n -in $script:ValueFlags) {
                $v = if ($null -ne $inline) { $inline } elseif ($i + 1 -lt $Arguments.Count) { $i++; [string]$Arguments[$i] } else { throw "--$n needs a value." }
                if ($n -eq 'param') { $params.Add($v) }
                elseif ($n -eq 'piece-parameters') { foreach ($kv in ($v -split ';' | Where-Object { $_ })) { $params.Add($kv) } } elseif ($flags.ContainsKey($n) -and $n -in 'items', 'vendors', 'families') { $flags[$n] = "$($flags[$n]),$v" } else { $flags[$n] = $v }
                continue
            }
            throw "Unknown option --$n. See: abstract-sentinel help"
        }
        $pos.Add($a)
    }
    return [pscustomobject]@{ Command = $(if ($pos.Count) { $pos[0].ToLowerInvariant() } else { '' }); Action = $(if ($pos.Count -gt 1) { $pos[1].ToLowerInvariant() } else { '' }); Rest = @($pos | Select-Object -Skip 2); Flags = $flags; Params = @($params) }
}
function Split-AbsList([string]$Text) { @($Text -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }

function Convert-AbsLegacy {
    # The old menus' --action and flags (abstract-sentinel-menu, abstract-discovery-menu) as commands of this tool.
    [CmdletBinding()]
    param([object]$Parsed, [string]$Menu = 'sentinel')
    $f = $Parsed.Flags
    $act = [string]$f['action']
    if ($f.ContainsKey('list')) { return [pscustomobject]@{ Command = 'list'; Action = $(if ($f['list'] -eq 'pieces') { 'items' } else { $f['list'] }); Rest = @(); Flags = $f; Params = $Parsed.Params } }
    if (-not $act) { return $Parsed }
    if ($f.ContainsKey('what-if-only')) { $f['what-if'] = $true }
    if ($f.ContainsKey('template-base')) { $f['base'] = $f['template-base'] }
    # The old Discovery menu: --workspace-group is the workspace's group, --resource-group where the in-Azure run goes.
    if ($f.ContainsKey('workspace-group') -and -not $f.ContainsKey('resource-group')) { $f['resource-group'] = $f['workspace-group'] }
    if ($f.ContainsKey('log-file') -and -not $f.ContainsKey('log')) { $f['log'] = $f['log-file'] }
    if ($f.ContainsKey('log') -and -not $f.ContainsKey('report-dir')) { $f['report-dir'] = Split-Path -Parent ([IO.Path]::GetFullPath($f['log'])) }
    if ($f.ContainsKey('playbooks')) { $f['playbooks-install'] = $f['playbooks'] }
    if ($f.ContainsKey('content')) { $f['content-parts'] = $f['content'] }
    $m = if ($Menu -eq 'discovery') {
        switch ($act) {
            'prereqs' { @('setup', 'status', '') } 'inventory' { if ($f['run-in'] -eq 'azure') { @('discovery', 'install', 'discovery-azure') } else { @('discovery', 'inventory', '') } }
            'workbook' { @('discovery', 'install', 'inventory-workbook') } 'export' { @('discovery', 'export', '') } 'cleanup' { @('discovery', 'remove', 'discovery-azure') }
            default { throw "Unknown --action $act." }
        }
    } else {
        switch ($act) {
            'prereqs' { @('setup', 'status', '') } 'workspace' { @('workspace', 'install', 'resource-group,workspace,sentinel') } 'deploy' { @('intake', 'install', 'solution') }
            'piece' { if (-not $f['piece']) { throw '--action piece needs --piece ID.' }; @('deploy', '', $f['piece']) } 'settings' { @('abstract', 'fields', '') }
            'check' { @('diagnose', '', '') } 'update' { @('intake', 'update', 'solution') } 'discovery' { @('discovery', 'inventory', '') }
            'remove' {
                $what = Split-AbsList ([string]$f['remove']); if (-not $what) { $what = @('content', 'rules') }
                $ids = @(); foreach ($w in $what) { switch ($w) { 'content' { $ids += 'solution', 'content' } 'rules' { $ids += 'intake', 'vendors', 'families' } 'endpoint' { $ids += 'intake' } 'workspace' { $ids += 'workspace' } 'resource-group' { $ids += 'resource-group' } } }
                @('remove', '', (@($ids | Select-Object -Unique) -join ','))
            }
            default { throw "Unknown --action $act." }
        }
    }
    if ($m[2] -and -not $f.ContainsKey('items')) { $f['items'] = $m[2] }
    return [pscustomobject]@{ Command = $m[0]; Action = $m[1]; Rest = @(); Flags = $f; Params = $Parsed.Params }
}

function Set-AbsFromFlags {
    # Command-line values over the settings file. Only what was given changes.
    [CmdletBinding()]
    param([hashtable]$Flags, [string[]]$Params)
    $s = $script:S.Settings
    $map = @{ subscription = { $s.subscriptionId = $args[0] }; 'resource-group' = { $s.resourceGroup = $args[0] }; workspace = { $s.workspace.name = $args[0] }
        location = { $s.location = $args[0] }; choice = { $s.content.choice = $args[0] }; vendors = { $s.intake.vendors = Split-AbsList $args[0] }
        families = { $s.intake.families = Split-AbsList $args[0] }; asim = { $s.intake.asim = Split-AbsList $args[0] }; 'lake-table' = { $s.intake.lakeTable = $args[0] }
        'lake-categories' = { $s.intake.lakeCategories = Split-AbsList $args[0] }; 'vendor-account' = { $s.abstract.vendorAccountId = $args[0] }
        'destination-name' = { $s.abstract.destinationName = $args[0] }; 'app-name' = { $s.identity.appName = $args[0] }; 'client-id' = { $s.identity.clientId = $args[0] }
        'principal-id' = { $s.identity.objectId = $args[0] }; 'key-vault' = { $s.keyVault.name = $args[0] }; days = { $s.discovery.days = [int]$args[0] }
        'output-folder' = { $s.discovery.outputFolder = $args[0] }; 'subscription-reader' = { $s.discovery.subscriptionReader = $args[0] -ne 'no' }
        'workspace-group' = { $s.discovery.workspaceResourceGroup = $args[0] }; 'key-days' = { $s.abstract.apiKeyDays = [int]$args[0] }; 'playbooks-install' = { $s.playbooks.install = $args[0] -eq 'yes' }; 'content-parts' = { $s.content.parts = Split-AbsList $args[0] } }
    foreach ($k in $map.Keys) { if ($Flags.ContainsKey($k)) { & $map[$k] $Flags[$k] } }
    if ($Flags['create-workspace']) { $s.workspace.create = $true }
    if ($Flags['store-once']) { $s.intake.storeOnce = $true }
    if ($Flags['content-hub']) { $s.intake.contentHub = $true }
    if ($Flags['inactive']) { $s.abstract.active = $false }
    foreach ($p in $Params) {
        if ($p -notmatch '^([A-Za-z0-9_-]+)\.([A-Za-z0-9_]+)=(.*)$') {
            if ($p -match '^([A-Za-z0-9_]+)=(.*)$' -and $Flags['piece']) { $p = "$($Flags['piece']).$p" } else { throw "--param takes ITEM.NAME=VALUE, for example --param rule-finding.enableRule=true (got '$p')." }
            [void]($p -match '^([A-Za-z0-9_-]+)\.([A-Za-z0-9_]+)=(.*)$')
        }
        if (-not $s.pieceParameters.Contains($Matches[1])) { $s.pieceParameters[$Matches[1]] = [ordered]@{} }
        $s.pieceParameters[$Matches[1]][$Matches[2]] = $Matches[3]
    }
    foreach ($v in @($s.intake.vendors)) { if ($v -notin @($script:S.Manifest.form.vendors.option)) { throw "Unknown vendor '$v'. List them: abstract-sentinel list vendors" } }
    foreach ($v in @($s.intake.vendors)) { $row = $script:S.Manifest.form.vendors | Where-Object option -EQ $v; if ($row.familyOnly -and $row.family -notin @($s.intake.families)) { $s.intake.families = @($s.intake.families) + $row.family } }
    foreach ($v in @($s.intake.families)) { if ($v -notin @($script:S.Manifest.form.families.id)) { throw "Unknown family '$v'. List them: abstract-sentinel list families" } }
}

function Initialize-AbsRun {
    [CmdletBinding()]
    param([hashtable]$Flags, [string]$Command)
    $script:S = New-AbsState
    $s = $script:S
    $s.Command = $Command
    $s.Yes = [bool]$Flags['yes']; $s.WhatIf = [bool]$Flags['what-if']; $s.NonInteractive = [bool]$Flags['non-interactive']
    $s.NoColor = [bool]$Flags['no-color']; $s.NoUpdateCheck = [bool]$Flags['no-update-check']
    if ($Flags['report-dir']) { $s.ReportDir = $Flags['report-dir'] }
    $s.SettingsPath = if ($Flags['settings']) { $Flags['settings'] } elseif (Test-Path -LiteralPath './abstract-sentinel.settings.json') { './abstract-sentinel.settings.json' } else { '' }
    $s.Settings = if ($s.SettingsPath -and (Test-Path -LiteralPath $s.SettingsPath)) { Import-AbsSettings $s.SettingsPath } else { New-AbsSettings }
    $eng = if ($Flags['engine']) { $Flags['engine'] } elseif ($env:ABSTRACT_SENTINEL_ENGINE) { $env:ABSTRACT_SENTINEL_ENGINE } else { $s.Settings.engine }
    if ($eng -notin 'cli', 'az') { throw "--engine is cli (Azure CLI) or az (Az PowerShell), not '$eng'." }
    $s.Engine = $eng; $s.Settings.engine = $eng
    $base = if ($Flags['base']) { $Flags['base'] } else { Get-AbsDefaultBase }
    [void](Import-AbsManifest $base)
    Initialize-AbsOutput
    if ($Command -notmatch '^list') { Start-AbsRunLog }
    if (-not $s.NoUpdateCheck -and (Test-AbsIsUrl $base)) { $l = Get-AbsLatest $base; if (Test-AbsNewer $l $script:AbsVersion) { $s.UpdateAvailable = $l } }
}

# ---------------------------------------------------------------------------------------------------------------------
# One item, one action
# ---------------------------------------------------------------------------------------------------------------------
$script:RestHandlers = @{
    app = @('Get-AbsAppStatus', 'Install-AbsApp', 'Remove-AbsApp'); 'managed-identity' = @('Get-AbsIdentityStatus', 'Install-AbsIdentity', 'Remove-AbsIdentity')
    'resource-group' = @('Get-AbsResourceGroupStatus', 'Install-AbsResourceGroup', 'Remove-AbsResourceGroup'); workspace = @('Get-AbsWorkspaceStatus', 'Install-AbsWorkspace', 'Remove-AbsWorkspace'); sentinel = @('Get-AbsSentinelStatus', 'Install-AbsSentinel', 'Remove-AbsSentinel')
    keyvault = @('Get-AbsVaultStatus', 'Install-AbsVault', 'Remove-AbsVault'); 'automation-rules' = @('Get-AbsAutomationStatus', 'Install-AbsAutomation', 'Remove-AbsAutomation')
    'abstract-key' = @('Get-AbsKeyStatus', 'Install-AbsKey', 'Remove-AbsKey'); 'abstract-key-new' = @('Get-AbsNewKeyStatus', 'Install-AbsNewKey', 'Remove-AbsNewKey')
    destination = @('Get-AbsDestinationStatus', 'Install-AbsDestination', 'Remove-AbsDestination')
}
function Get-AbsItemStatus {
    [CmdletBinding()]
    param([object]$Item)
    try {
        if ($Item.kind -eq 'template') { return (Get-AbsTemplateStatus $Item) }
        if ($script:RestHandlers.ContainsKey($Item.id)) { return (& $script:RestHandlers[$Item.id][0]) }
        return [pscustomobject]@{ State = 'action'; Detail = 'runs on request' }
    } catch { return [pscustomobject]@{ State = 'unknown'; Detail = $_.Exception.Message } }
}
function Invoke-AbsItem {
    [CmdletBinding()]
    param([object]$Item, [ValidateSet('status', 'install', 'update', 'remove', 'run')][string]$Action)
    if ($Action -eq 'status') {
        $st = Get-AbsItemStatus $Item
        $line = '{0,-34} {1,-17} {2}' -f $Item.id, $st.State, $st.Detail
        if ($st.State -eq 'installed') { Write-AbsOk $line } elseif ($st.State -in 'not installed', 'action') { Write-AbsInfo $line } else { Write-AbsCheck $line }
        Add-AbsStep $Item.section $Item.id 'status' $(if ($st.State -in 'update available', 'failed', 'unknown', 'partly installed') { 'warning' } else { 'ok' }) "$($st.State): $($st.Detail)"
        return $true
    }
    if ($Item.kind -eq 'template') {
        if ($Action -eq 'remove') { return (Remove-AbsTemplateItem $Item) }
        return (Install-AbsTemplateItem -Item $Item -Action $(if ($Action -eq 'run') { 'install' } else { $Action }))
    }
    if ($script:RestHandlers.ContainsKey($Item.id)) {
        $h = $script:RestHandlers[$Item.id]
        Connect-AbsAzure | Out-Null
        if ($Action -eq 'remove') { return (& $h[2]) }
        return (& $h[1])
    }
    switch ($Item.id) {
        'playbook-test' { return (Invoke-AbsPlaybookTest -Playbook $script:S.InMemory['flag:playbook']) }
        'inventory' { return (Invoke-AbsInventory) }
        'assessment' { return (Invoke-AbsAssessment) }
        'export' { return (Export-AbsDiscovery) }
        'compare' { return (Invoke-AbsCompare) }
    }
    if ($Action -eq 'remove') { Write-AbsInfo "$($Item.label) makes nothing to remove."; return $true }
    throw "No handler for $($Item.id)."
}
function Invoke-AbsItems {
    # Several items in order; a failure stops the ones after it unless the action is status.
    [CmdletBinding()]
    param([object[]]$Items, [string]$Action)
    if ($Action -eq 'remove') {
        # Whatever order they were named in: what uses a thing is removed before the thing (playbooks before the API
        # connector they call, content before the workspace, the workspace before its resource group).
        $rank = { param($i) switch -Regex ($i.id) {
                '^(destination|abstract-key-new|abstract-key)$' { 0 } '^automation-rules$' { 1 } '^playbook-(enrich|verdict|tune)$' { 2 }
                '^(playbook-connector)$' { 3 } '^(parser)$' { 5 } '^(intake|solution|content)$' { 7 } '^(app|managed-identity)$' { 8 }
                '^keyvault$' { 9 } '^sentinel$' { 10 } '^workspace$' { 11 } '^resource-group$' { 12 }
                default { if ($i.group -in 'vendor', 'family') { 6 } else { 4 } } } }
        $Items = @($Items | Sort-Object -Stable { & $rank $_ })
    }
    $ok = $true
    foreach ($i in $Items) {
        $r = Invoke-AbsItem -Item $i -Action $Action
        if (-not $r -and $script:S.WhatIf -and $Action -ne 'status') {
            if (-not @($script:S.Steps | Where-Object { $_.item -eq $i.id -and $_.result -eq 'preview' })) { Add-AbsStep $i.section $i.id $Action 'preview' 'previewed; not changed' }
            $rest = @($Items | Select-Object -Skip ([array]::IndexOf($Items, $i) + 1))
            if ($rest) { Write-AbsInfo "The preview stops here: $(@($rest | ForEach-Object id) -join ', ') need $($i.id) in place before Azure can preview them." }
            break
        }
        if (-not $r) { $ok = $false; if ($Action -ne 'status') { Write-AbsCheck "Stopped after $($i.id)."; break } }
    }
    return $ok
}

# ---------------------------------------------------------------------------------------------------------------------
# The Abstract destination fields as a file (what the old menus' settings action wrote), read from Azure only
# ---------------------------------------------------------------------------------------------------------------------
function Export-AbsDestinationSheet {
    # One set of Abstract destination fields per Data Collection Rule: the main rule and every family rule (tagged
    # abstract-lane-family), as the old menus' settings action wrote them. Read from Azure; the client secret is never written.
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Connect-AbsAzure | Out-Null
    $s = $script:S.Settings
    $all = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionRules?api-version=2023-03-11"
    $rules = @($s.intake.dataCollectionRuleName) + @(@($all.value) | Where-Object { $_.PSObject.Properties['tags'] -and $_.tags -and $_.tags.PSObject.Properties['abstract-lane-family'] } | ForEach-Object name)
    $rows = @(); $n = 0
    foreach ($rule in ($rules | Select-Object -Unique)) {
        $n++
        $f = Get-AbsDestinationFields -Rule $rule
        Write-AbsOut "Destination ${n}: rule $rule"
        foreach ($k in $f.Keys) { $rows += [pscustomobject]@{ destination = $n; rule = $rule; abstract_key = $k; value = $f[$k] } }
        $rows += [pscustomobject]@{ destination = $n; rule = $rule; abstract_key = 'client_secret'; value = "(not written: Key Vault $($s.keyVault.name) secret $($s.keyVault.clientSecretName))" }
        foreach ($r in @($rows | Where-Object destination -EQ $n)) { Write-AbsOut ('  {0,-26} {1}' -f $r.abstract_key, $r.value) }
    }
    $base = Join-Path (Get-AbsReportDir) 'abstract-sentinel-destination-fields'
    if (-not $PSCmdlet.ShouldProcess($base, 'write fields')) { return $false }
    $rows | Export-Csv -LiteralPath "$base.csv" -NoTypeInformation
    @{ integration = 'Azure Sentinel Destination'; where_in_abstract = 'Pipelines > Integrations > Available > Azure Sentinel Destination'; destinations = $n; fields = @($rows) } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath "$base.json" -Encoding utf8
    Add-AbsStep 'abstract' 'fields' 'run' 'ok' "$n destination(s), $base.csv"
    Write-AbsOk "Wrote $base.csv and .json: $n destination(s), one per Data Collection Rule"
    return $true
}

# ---------------------------------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsSectionItems([string]$Section, [hashtable]$Flags, [string]$Default = '') {
    if ($Flags['items']) { return (Resolve-AbsItemList (Split-AbsList $Flags['items'])) }
    if ($Default) { return (Resolve-AbsItemList (Split-AbsList $Default)) }
    return @(Get-AbsItem -Section $Section)
}
function Invoke-AbsCommand {
    [CmdletBinding()]
    param([object]$P)
    $f = $P.Flags
    if ($f['playbook']) { $script:S.InMemory['flag:playbook'] = $f['playbook'] }
    switch ($P.Command) {
        'setup' {
            $only = Split-AbsList ([string]$f['items'])
            $act = if ($P.Action) { $P.Action } else { 'status' }
            [void](Invoke-AbsSetup -Action $act -Only $only); return $true
        }
        'settings' {
            $act = if ($P.Action) { $P.Action } else { 'show' }
            $path = if ($f['file']) { $f['file'] } elseif ($script:S.SettingsPath) { $script:S.SettingsPath } else { './abstract-sentinel.settings.json' }
            switch ($act) {
                'new' { if ((Test-Path -LiteralPath $path) -and -not $script:S.Yes) { throw "$path exists; add --yes to replace it." }; Export-AbsSettings -Settings $script:S.Settings -Path $path; Write-AbsOk "Wrote $path (no secrets)"; Add-AbsStep 'settings' 'file' 'new' 'changed' $path; return $true }
                'save' { Export-AbsSettings -Settings $script:S.Settings -Path $path; Write-AbsOk "Saved $path (no secrets)"; Add-AbsStep 'settings' 'file' 'save' 'changed' $path; return $true }
                'show' { Write-AbsOut ($script:S.Settings | ConvertTo-Json -Depth 20); Add-AbsStep 'settings' 'file' 'show' 'ok' $path; return $true }
                'export-arm' { $out = if ($f['out']) { $f['out'] } else { 'abstract-sentinel.parameters.json' }; [void](Export-AbsArmParameters -Settings $script:S.Settings -Path $out); Write-AbsOk "Wrote ARM parameters $out (secure parameters left out)"; Add-AbsStep 'settings' 'arm' 'export' 'changed' $out; return $true }
                'import-arm' {
                    if (-not $f['file']) { throw 'settings import-arm needs --file PARAMETERS.json' }
                    $r = Import-AbsArmParameters -Settings $script:S.Settings -Path $f['file']
                    if ($r.IgnoredSecrets) { Write-AbsCheck "Ignored secret parameter(s) in the file: $($r.IgnoredSecrets -join ', '). Secrets go in Key Vault, never in settings." }
                    $save = if ($f['out']) { $f['out'] } else { $path }
                    Export-AbsSettings -Settings $r.Settings -Path $save
                    Write-AbsOk "Imported $($f['file']) into $save"; Add-AbsStep 'settings' 'arm' 'import' 'changed' "$($f['file']) -> $save"; return $true
                }
                default { throw "settings takes new, show, save, export-arm or import-arm (not '$act')." }
            }
        }
        { $_ -in 'identity', 'workspace', 'intake', 'content', 'playbooks', 'abstract', 'discovery' } {
            $sec = $P.Command
            $act = if ($P.Action) { $P.Action } else { 'status' }
            if ($sec -eq 'playbooks' -and $act -eq 'test') { return (Invoke-AbsPlaybookTest -Playbook ([string]$f['playbook'])) }
            if ($sec -eq 'abstract' -and $act -eq 'fields') { return (Export-AbsDestinationSheet) }
            if ($sec -eq 'discovery' -and $act -in 'inventory', 'assessment', 'compare', 'export') { return (Invoke-AbsItem -Item (Get-AbsItem -Id $act) -Action 'run') }
            if ($act -notin 'status', 'install', 'update', 'remove') { throw "$sec takes status, install, update or remove (not '$act')." }
            $default = switch ($sec) { 'intake' { if ($act -eq 'status') { '' } else { 'intake' } } 'content' { if ($act -eq 'status') { '' } else { 'content' } } 'discovery' { if ($act -eq 'status') { 'discovery-azure,inventory-workbook' } else { '' } } default { '' } }
            $items = @(Get-AbsSectionItems $sec $f $default | Where-Object { $act -eq 'status' -or $_.kind -ne 'action' })
            if ($act -ne 'status' -and -not $f['items'] -and $sec -in 'discovery') { throw 'discovery install and remove need --items discovery-azure or inventory-workbook.' }
            Write-AbsHeading "$($script:Sections[$sec].key). $($script:Sections[$sec].label): $act"
            if ($act -eq 'status') { Connect-AbsAzure | Out-Null }
            return (Invoke-AbsItems -Items $items -Action $act)
        }
        { $_ -in 'deploy', 'remove', 'status' } {
            if (-not $f['items']) { throw "$($P.Command) needs --items, for example --items rules,workbook. List them: abstract-sentinel list items" }
            $act = @{ deploy = 'install'; remove = 'remove'; status = 'status' }[$P.Command]
            if ($act -eq 'status') { Connect-AbsAzure | Out-Null }
            return (Invoke-AbsItems -Items (Resolve-AbsItemList (Split-AbsList $f['items'])) -Action $act)
        }
        'diagnose' { return (Invoke-AbsDiagnose) }
        { $_ -in 'reports', 'report' } { Show-AbsReports; return $true }
        'update' { return (Update-AbsSentinelTool -CheckOnly:([bool]$f['check'])) }
        'list' {
            switch ($(if ($P.Action) { $P.Action } else { 'items' })) {
                'items' { foreach ($i in (Get-AbsItem)) { [Console]::Out.WriteLine(('{0,-10} {1,-38} {2,-9} {3}' -f $i.section, $i.id, $i.kind, $i.label)) } }
                'sections' { foreach ($k in $script:Sections.Keys) { [Console]::Out.WriteLine(('{0}  {1,-10} {2}' -f $script:Sections[$k].key, $k, $script:Sections[$k].label)) } }
                'vendors' { foreach ($v in $script:S.Manifest.form.vendors) { [Console]::Out.WriteLine(('{0,-24} {1,-40} family {2}' -f $v.option, $v.label, $v.family)) } }
                'families' { foreach ($v in $script:S.Manifest.form.families) { [Console]::Out.WriteLine(('{0,-10} {1}' -f $v.id, $v.text)) } }
                'asim' { foreach ($v in $script:S.Manifest.form.asim) { [Console]::Out.WriteLine(('{0,-16} {1}' -f $v.id, $v.text)) } }
                'lake' { foreach ($v in $script:S.Manifest.form.lake) { [Console]::Out.WriteLine(('{0,-16} {1}' -f $v.id, $v.text)) } }
                default { throw 'list takes items, sections, vendors, families, asim or lake.' }
            }
            return $true
        }
        default { throw "Unknown command '$($P.Command)'. See: abstract-sentinel help" }
    }
}

# ---------------------------------------------------------------------------------------------------------------------
# The menu
# ---------------------------------------------------------------------------------------------------------------------
function Show-AbsSectionMenu {
    [CmdletBinding()]
    param([string]$Section)
    $label = $script:Sections[$Section].label
    while ($true) {
        Write-AbsHeading "$($script:Sections[$Section].key). $label"
        $items = @(Get-AbsItem -Section $Section)
        $choices = @($items | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.label)  [$($_.id)]" } })
        $choices += [pscustomobject]@{ value = '__status__'; label = 'Status of everything in this section' }
        $choices += [pscustomobject]@{ value = '__back__'; label = 'Back' }
        $pick = Select-AbsOne 'Item' $choices $choices.Count
        if ($pick -eq '__back__') { return }
        try {
            if ($pick -eq '__status__') { Connect-AbsAzure | Out-Null; [void](Invoke-AbsItems -Items $items -Action 'status'); continue }
            $item = Get-AbsItem -Id $pick
            Write-AbsInfo $item.what
            $st = Get-AbsItemStatus $item
            Write-AbsInfo "Now: $($st.State). $($st.Detail)"
            $acts = if ($item.kind -eq 'action') { @('run') } else { @('install', 'update', 'remove', 'status') }
            $a = Select-AbsOne 'Action' @(($acts + 'back') | ForEach-Object { [pscustomobject]@{ value = $_; label = $_ } }) 1
            if ($a -eq 'back') { continue }
            [void](Invoke-AbsItem -Item $item -Action $a)
        } catch [System.OperationCanceledException] { throw } catch { Write-AbsFail $_.Exception.Message; Add-AbsStep $Section $pick 'menu' 'failed' $_.Exception.Message }
    }
}
function Show-AbsSettingsMenu {
    [CmdletBinding()]
    param()
    $s = $script:S.Settings
    Write-AbsHeading '2. Settings'
    Write-AbsInfo "File: $(if ($script:S.SettingsPath) { $script:S.SettingsPath } else { '(none yet)' }). It holds choices and names, never a secret."
    $a = Select-AbsOne 'Settings' @(
        [pscustomobject]@{ value = 'edit'; label = 'Answer the questions (resource group, workspace, vendors, ASIM, lake, content, Abstract)' }
        [pscustomobject]@{ value = 'load'; label = 'Load a settings file' }
        [pscustomobject]@{ value = 'save'; label = 'Save the settings file' }
        [pscustomobject]@{ value = 'export-arm'; label = 'Export an ARM parameters file for the full template' }
        [pscustomobject]@{ value = 'import-arm'; label = 'Import an ARM parameters file' }
        [pscustomobject]@{ value = 'show'; label = 'Show the settings' }
        [pscustomobject]@{ value = 'back'; label = 'Back' }) 1
    switch ($a) {
        'edit' {
            Connect-AbsAzure | Out-Null
            $subs = @(Get-AbsSubscriptionList)
            if ($subs.Count -gt 1) { $pick = Select-AbsOne 'Subscription' @($subs | ForEach-Object { [pscustomobject]@{ value = $_.Id; label = "$($_.Name) ($($_.Id))" } }) ([Math]::Max(1, [array]::IndexOf(@($subs.Id), $script:S.Account.SubscriptionId) + 1)); if ($pick -ne $script:S.Account.SubscriptionId) { Set-AbsSubscription $pick } }
            $s.subscriptionId = $script:S.Account.SubscriptionId
            $s.resourceGroup = Read-AbsValue 'Resource group' ($(if ($s.resourceGroup) { $s.resourceGroup } else { 'abstract-sentinel' })) '^[-\w\._\(\)]{1,90}$' 'Use up to 90 letters, digits, - _ . ( )'
            $s.location = Read-AbsValue 'Region' $s.location '^[a-z0-9]+$' 'Use a region name such as eastus.'
            $s.workspace.name = ''; Select-AbsWorkspace
            Write-AbsInfo $script:S.Manifest.form.texts.nativeVendors
            $s.intake.vendors = Select-AbsMany 'Vendor tables' @($script:S.Manifest.form.vendors | ForEach-Object { [pscustomobject]@{ value = $_.option; label = "$($_.label) -> $(@($_.tables) -join ', ')" } }) @($s.intake.vendors)
            Write-AbsInfo $script:S.Manifest.form.texts.laneFamilies
            $s.intake.families = Select-AbsMany 'Families with their own rule' @($script:S.Manifest.form.families | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @($s.intake.families)
            Write-AbsInfo $script:S.Manifest.form.texts.excludeAsimFromAbstractTable
            $s.intake.storeOnce = Read-AbsYesNo 'Store each event once' ([bool]$s.intake.storeOnce)
            $s.intake.asim = Select-AbsMany 'Microsoft ASIM tables to write' @($script:S.Manifest.form.asim | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @($s.intake.asim)
            if (Read-AbsYesNo 'Send some event categories to a lake table' ([bool]$s.intake.lakeTable)) {
                $s.intake.lakeTable = Read-AbsValue 'Lake table (ends in _CL)' ($(if ($s.intake.lakeTable) { $s.intake.lakeTable } else { 'AbstractLake_CL' })) '^[A-Za-z][A-Za-z0-9_]{0,40}_CL$' 'Letters, digits and _, ending in _CL.'
                $s.intake.lakeCategories = Select-AbsMany 'Categories for the lake' @($script:S.Manifest.form.lake | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @($s.intake.lakeCategories)
            } else { $s.intake.lakeTable = ''; $s.intake.lakeCategories = @() }
            $s.content.choice = Select-AbsOne 'What the full deployment sets up' @($script:S.Manifest.form.choices | ForEach-Object { [pscustomobject]@{ value = $_.value; label = $_.label } }) 3
            $s.abstract.vendorAccountId = Read-AbsValue 'Abstract vendor account ID' $s.abstract.vendorAccountId '^[A-Za-z0-9_-]{0,64}$' 'Letters, digits, - and _.'
            $s.abstract.destinationName = Read-AbsValue 'Name of the destination in Abstract' $s.abstract.destinationName '^[^"\\]{1,100}$' 'Up to 100 characters, no quotes.'
            if (-not $script:S.SettingsPath) { $script:S.SettingsPath = './abstract-sentinel.settings.json' }
            Export-AbsSettings -Settings $s -Path $script:S.SettingsPath; Write-AbsOk "Saved $($script:S.SettingsPath)"; Add-AbsStep 'settings' 'file' 'edit' 'changed' $script:S.SettingsPath
        }
        'load' { $p = Read-AbsValue 'Settings file' './abstract-sentinel.settings.json'; $script:S.Settings = Import-AbsSettings $p; $script:S.SettingsPath = $p; $script:S.Account = $null; Write-AbsOk "Loaded $p" }
        'save' { $p = Read-AbsValue 'Save to' ($(if ($script:S.SettingsPath) { $script:S.SettingsPath } else { './abstract-sentinel.settings.json' })); Export-AbsSettings -Settings $s -Path $p; $script:S.SettingsPath = $p; Write-AbsOk "Saved $p" }
        'export-arm' { $p = Read-AbsValue 'ARM parameters file' 'abstract-sentinel.parameters.json'; [void](Export-AbsArmParameters -Settings $s -Path $p); Write-AbsOk "Wrote $p" }
        'import-arm' { $p = Read-AbsValue 'ARM parameters file to import' 'abstract-sentinel.parameters.json'; $r = Import-AbsArmParameters -Settings $s -Path $p; if ($r.IgnoredSecrets) { Write-AbsCheck "Ignored secret parameter(s): $($r.IgnoredSecrets -join ', ')" }; Write-AbsOk "Imported $p (save the settings to keep it)" }
        'show' { Write-AbsOut ($s | ConvertTo-Json -Depth 20) }
    }
}
function Show-AbsMenu {
    [CmdletBinding()]
    param()
    try { Connect-AbsAzure | Out-Null } catch { Write-AbsLog "not signed in yet: $($_.Exception.Message)" }
    while ($true) {
        [Console]::Out.WriteLine('')
        Show-AbsHeader
        $entries = @(foreach ($k in $script:Sections.Keys) { [pscustomobject]@{ value = $k; key = $script:Sections[$k].key; label = $script:Sections[$k].label } })
        $entries += [pscustomobject]@{ value = 'diagnose'; key = 'D'; label = 'Diagnose (read-only)' }
        $entries += [pscustomobject]@{ value = 'reports'; key = 'R'; label = 'Reports' }
        $entries += [pscustomobject]@{ value = 'update'; key = 'U'; label = "Update$(if ($script:S.UpdateAvailable) { " (version $($script:S.UpdateAvailable) is available)" })" }
        $entries += [pscustomobject]@{ value = 'quit'; key = 'Q'; label = 'Quit' }
        $pick = Select-AbsOne 'Choose' $entries $entries.Count
        try {
            switch ($pick) {
                'quit' { return }
                'setup' { $a = Select-AbsOne 'Setup' @([pscustomobject]@{ value = 'status'; label = 'Check' }, [pscustomobject]@{ value = 'install'; label = 'Install what is missing (pinned versions)' }) 1; [void](Invoke-AbsSetup -Action $a) }
                'settings' { Show-AbsSettingsMenu }
                'diagnose' { [void](Invoke-AbsDiagnose) }
                'reports' { Show-AbsReports }
                'update' { [void](Update-AbsSentinelTool) }
                default { Show-AbsSectionMenu $pick }
            }
        } catch [System.OperationCanceledException] { throw } catch { Write-AbsFail $_.Exception.Message; Add-AbsStep 'menu' $pick 'menu' 'failed' $_.Exception.Message }
    }
}

function Invoke-AbstractSentinel {
    <#
    .SYNOPSIS
        Abstract Security for Microsoft Sentinel: the menu, or one command (abstract-sentinel help).
    .EXAMPLE
        abstract-sentinel
    .EXAMPLE
        abstract-sentinel deploy --items rules,workbook --settings ./x.json --yes
    #>
    [CmdletBinding(PositionalBinding = $false)]
    param([Parameter(ValueFromRemainingArguments)][object[]]$Arguments = @(), [string]$LegacyMenu = '', [switch]$PassThru)
    # In PowerShell, a,b arrives as an array: it is the comma list the option means.
    $argv = @(foreach ($a in $Arguments) {
            if ($a -is [System.Collections.IDictionary]) { (@($a.Keys | ForEach-Object { "$_=$($a[$_])" }) -join ';') }
            elseif ($a -is [System.Collections.IList] -and $a -isnot [string]) { (@($a) -join ',') } else { [string]$a } })
    $early = $null
    try { $p = ConvertFrom-AbsArgs $argv } catch { [Console]::Error.WriteLine($_.Exception.Message); $early = 2 }
    if ($null -eq $early -and ($p.Flags['help'] -or $p.Command -in 'help', '-h')) { [Console]::Out.WriteLine($script:Help); $early = 0 }
    if ($null -eq $early -and $p.Command -eq 'version') { [Console]::Out.WriteLine("abstract-sentinel $script:AbsVersion"); $early = 0 }
    if ($null -eq $early -and $p.Flags['legacy-menu']) { $LegacyMenu = $p.Flags['legacy-menu'] }
    if ($null -eq $early) { try { $p = Convert-AbsLegacy $p $(if ($LegacyMenu) { $LegacyMenu } else { 'sentinel' }) } catch { [Console]::Error.WriteLine($_.Exception.Message); $early = 2 } }
    $cmd = if ($null -eq $early -and $p.Command) { $p.Command } else { 'menu' }
    if ($null -eq $early) { try { Initialize-AbsRun -Flags $p.Flags -Command ((@($cmd, $p.Action) | Where-Object { $_ }) -join ' ') } catch { [Console]::Error.WriteLine("abstract-sentinel: $($_.Exception.Message)"); $early = 2 } }
    if ($null -ne $early) { if ($PassThru) { return $early }; return }
    $code = 0
    try {
        Set-AbsFromFlags -Flags $p.Flags -Params $p.Params
        if ($cmd -eq 'menu') {
            if ($script:S.NonInteractive) { throw [System.ArgumentException]::new('--non-interactive needs a command. See: abstract-sentinel help') }
            Show-AbsMenu
        } else {
            if ($cmd -notin 'list', 'reports', 'report') {
                try { Connect-AbsAzure | Out-Null } catch { Write-AbsLog "not signed in: $($_.Exception.Message)" }
                Show-AbsHeader
            }
            $ok = Invoke-AbsCommand $p
            if ($ok -eq $false -and $script:S.ExitCode -eq 0) { $script:S.ExitCode = 1 }
        }
        $code = $script:S.ExitCode
    } catch [System.OperationCanceledException] { $code = 5 }
    catch [System.ArgumentException] { Write-AbsFail $_.Exception.Message; $code = 2 }
    catch {
        Write-AbsFail $_.Exception.Message
        Write-AbsLog ($_.ScriptStackTrace)
        $code = if ($_.Exception.Message -match '^Not signed in|is not installed') { 4 } else { 1 }
    }
    $script:S.ExitCode = $code
    if ($script:S.SettingsPath -and $script:S.Settings -and $cmd -notin 'list') {
        try { Export-AbsSettings -Settings $script:S.Settings -Path $script:S.SettingsPath } catch { Write-AbsLog "settings not saved: $($_.Exception.Message)" }
    }
    $rep = Complete-AbsRun
    if ($rep -and $cmd -notin 'list') { [Console]::Out.WriteLine(('{0}Report: {1}{2}' -f (Get-AbsColour 'dim'), $rep.Html, (Get-AbsColour 'off'))) }
    if ($PassThru) { return $code }
}
Set-Alias -Name 'abstract-sentinel' -Value Invoke-AbstractSentinel
Export-ModuleMember -Function Invoke-AbstractSentinel -Alias 'abstract-sentinel'
