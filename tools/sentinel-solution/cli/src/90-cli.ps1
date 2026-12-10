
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
  setup      status | install | update [--items name,...]  PowerShell modules, az extensions, resource providers, your roles
  settings   new | show | save | export-arm | import-arm [--file F] [--out F]
  identity   status | install | update | remove [--items app,managed-identity]
  workspace  status | install | update | remove [--items resource-group,workspace,sentinel]
  intake     status | install | update | remove [--items intake,vendor-okta,family-csl,data-connector,solution,...]
  content    status | install | update | remove [--items content,parser,workbook,rules,hunting,hub,...]
  playbooks  status | install | update | remove | test [--items keyvault,playbook-connector,playbooks,automation-rules,automation-grant] [--playbook NAME]
             test [--insight ID] [--src-ip IP]: a real Abstract insight id and address on the test incident
  abstract   status | install | update | remove | fields [--items abstract-key,abstract-key-new,destination]
  discovery  status | inventory | assessment | compare | export | deploy | report | remove | install | update [--items ...]
             [--days N] [--subscription-reader yes|no] [--output-folder DIR] (beside the report folder when relative)
             compare and assessment: [--price-per-gb USD] [--reduction-pct N] [--keep-pct N] the report's model values
             (defaults 4.3, 30 and 20) for this run; settings new or save with them writes them for the menu
             deploy: runs the inventory inside Azure (the Discovery template; what-if, then asks). report: downloads the
             run's report.html, inventory.zip and log. remove: deletes the run, its role assignments and records outside
             the group, then the group (the old teardown.sh). remove --items discovery-azure,inventory-workbook: one item
  diagnose   reads every part and reports what is installed, data flowing, errors, rule health and playbook runs
             [--defender] also the Defender XDR incidents and alerts that name Abstract
             (as the Abstract app when its client secret is at hand, from AZURE_CLIENT_SECRET or Key Vault, with
             SecurityIncident.Read.All and SecurityAlert.Read.All granted; otherwise an interactive Microsoft Graph sign-in)
  bundle     zips the logs, the settings (no secrets), every call's correlation id and the deployments' operations
  routing    which events go to which table under the fallback table choice, and the measured volume effect
  versions   what is installed against the latest, per item
  browse     KIND    pick lists of what exists in Azure, with Create new, View, Update and Delete. KIND: tenant,
             subscription, resource-group, workspace, sentinel, dce, dcr, keyvault, app, service-principal,
             managed-identity, logic-app, api-connection, event-hub
  remove     --items a,b   deletes those items, after a preview of what goes and a warning that edits to them are lost.
             A re-run never removes anything: an item turned off stays in Azure and is listed as kept.
  uninstall  [--tables]  deletes the content stack; the data stack's workspace, tables, endpoint and rules stay.
             --tables then offers to drop each table, by typing its name
  reports    lists the run records in the report folder
  report     the same as reports
  update     [--check]                                 checks the manifest and offers the new version
  list       items | sections | vendors | families | asim | lake   what can be installed
  version | help           also --help

Options
  --settings FILE          the settings file (JSON, no secrets). Default ./abstract-sentinel.settings.json when it exists
  --engine cli|az          Azure CLI (default) or Az PowerShell; both deploy the same templates
  --yes                    confirm every change (after its preview)
  --what-if                preview only: run Azure what-if and stop before any change
  --non-interactive        never ask; take defaults; a change without --yes stops with exit code 5
  --no-color               plain text (also NO_COLOR) --no-update-check   do not check for a new version
  --verbose | --debug      say more; --debug shows every Azure call and its correlation id (stderr, and the log)
  --transcript             also write a transcript of the session (secrets removed) beside the log
  --banner compact|default|full   the banner layout (default: by terminal width)
  --start SECTION          open the menu at a section, for example --start discovery (the Discovery one-line start)
  --input-file FILE        answer the menu's questions from FILE, one answer per line (for scripted runs)
  --fallback-table whenNeeded|always|off   which events also go to AbstractEventLogs_CL (default for a new setup:
                           whenNeeded). off stores nothing that no vendor, family, ASim or lake table takes
  --grant-automation-role  allow the one role grant this tool makes: Microsoft Sentinel Automation Contributor for Azure
                           Security Insights on the resource group, so automation rules can run the playbooks (off by default)
  --incremental            install the full template as plain deployments, not as the two deployment stacks
                           (both stacks let go of what is turned off; nothing is deleted by an install)
  --report-dir DIR         where the log, JSON record, HTML summary and Discovery output go (default ./abstract-sentinel-reports)
  --base URL|DIR           where the manifest and templates come from (default: where this tool was installed from)
  --subscription ID  --resource-group NAME  --workspace NAME  --location REGION  --create-workspace
  --choice dataplane|content|dataplane-content|everything   --vendors a,b  --families a,b  --asim all|a,b
  --store-once             the same as --fallback-table whenNeeded
  --lake-table NAME_CL  --lake-categories a,b  --content-hub  --vendor-account ID  --destination-name NAME  --inactive
  --app-name NAME  --client-id GUID  --principal-id GUID  --key-vault NAME  --playbook NAME  --days N  --key-days N
  --destination-name NAME  the main rule's Abstract destination; each family rule's is NAME-<family>. Default
                           sentinel-<workspace>, the name the template's createAbstractDestination gives, so both find
                           the same destinations
  --param ITEM.NAME=VALUE  a template parameter for one item (repeatable)
  --parameters-file FILE --piece ITEM   template parameters for one item from an ARM parameters file (secrets left out)
  --file F  --out F        the file settings import-arm reads and settings export-arm writes
  --width N                the terminal width to lay out for (default: measured)
  Kept from the earlier scripts (deploy.sh, teardown.sh, the Discovery menu), each mapped to a command above:
  --action prereqs|workspace|deploy|piece|settings|check|update|discovery|remove    --piece ID  (with --action piece)
  --action remove [--remove content,rules,endpoint,workspace,resource-group]        default content,rules
  --content connector,parsers,analytics-rules,hunting-queries,workbooks,automation-rules   --playbooks yes|no
  --list items|pieces|sections|vendors|families|asim|lake   --template-base URL|DIR (the same as --base)
  --what-if-only (the same as --what-if)   --log FILE | --log-file FILE (the report folder becomes FILE's folder)
  --piece-parameters 'A=1;B=2'  --param values in one string   --legacy-menu sentinel|discovery  which script's --action
  --run-in local|azure  --workspace-group NAME  (Discovery menu: where the inventory runs, the workspace's group)

Examples
  abstract-sentinel deploy --items rules,workbook --settings ./x.json --yes
  abstract-sentinel intake install --items intake --what-if
  abstract-sentinel playbooks test --playbook Abstract-Enrich-Incident --yes
  abstract-sentinel diagnose --non-interactive
'@

$script:ValueFlags = @('settings', 'engine', 'report-dir', 'base', 'subscription', 'resource-group', 'workspace', 'location', 'choice', 'vendors', 'families',
    'asim', 'lake-table', 'lake-categories', 'vendor-account', 'destination-name', 'app-name', 'client-id', 'principal-id', 'key-vault', 'playbook', 'days',
    'param', 'items', 'file', 'out', 'action', 'piece', 'content', 'playbooks', 'remove', 'list', 'template-base', 'log', 'run-in', 'workspace-group',
    'subscription-reader', 'output-folder', 'key-days', 'log-file', 'piece-parameters', 'legacy-menu', 'fallback-table', 'banner',
    'input-file', 'width', 'start', 'parameters-file', 'insight', 'src-ip', 'price-per-gb', 'reduction-pct', 'keep-pct')
$script:SwitchFlags = @('yes', 'what-if', 'non-interactive', 'no-color', 'no-update-check', 'create-workspace', 'store-once', 'content-hub', 'inactive', 'check', 'what-if-only', 'help', 'debug', 'verbose',
    'transcript', 'incremental', 'defender', 'tables', 'grant-automation-role')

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
        'workspace-group' = { $s.discovery.workspaceResourceGroup = $args[0] }; 'key-days' = { $s.abstract.apiKeyDays = [int]$args[0] }; 'playbooks-install' = { $s.playbooks.install = $args[0] -eq 'yes' }; 'content-parts' = { $known = @('connector', 'parsers', 'analytics-rules', 'hunting-queries', 'workbooks', 'automation-rules'); $parts = @(Split-AbsList $args[0]); $bad = @($parts | Where-Object { $_ -notin $known }); if ($bad.Count) { throw [ArgumentException]::new("--content: unknown part $($bad -join ', '). The parts are $($known -join ', ').") }; $s.content.parts = $parts } }
    foreach ($k in $map.Keys) { if ($Flags.ContainsKey($k)) { & $map[$k] $Flags[$k] } }
    # The report's model values: written into its queries, so only a plain number in range passes.
    foreach ($o in @(@('price-per-gb', 'pricePerGb', 1000), @('reduction-pct', 'reductionPct', 100), @('keep-pct', 'keepPct', 100))) {
        if (-not $Flags.ContainsKey($o[0])) { continue }
        $t = ([string]$Flags[$o[0]]).Trim()
        if ($t -notmatch '^\d{1,6}(\.\d{1,6})?$' -or [double]::Parse($t, [Globalization.CultureInfo]::InvariantCulture) -gt $o[2]) { throw [ArgumentException]::new("--$($o[0]) is a number from 0 to $($o[2]) (not '$t').") }
        $s.discovery[$o[1]] = $t
    }
    if ($Flags['create-workspace']) { $s.workspace.create = $true }
    if ($Flags['store-once']) { $s.intake.storeOnce = $true; $s.intake.fallbackTable = 'whenNeeded' }
    if ($Flags.ContainsKey('fallback-table')) {
        $fb = [string]$Flags['fallback-table']
        $m = @('whenNeeded', 'always', 'off') | Where-Object { $_ -eq $fb } | Select-Object -First 1
        if (-not $m) { throw [System.ArgumentException]::new("--fallback-table is whenNeeded, always or off (not '$fb').") }
        $s.intake.fallbackTable = $m; $s.intake.storeOnce = $m -eq 'whenNeeded'
    }
    if ($Flags['incremental']) { $s.install.mode = 'incremental' }
    if ($Flags['grant-automation-role']) { $s.playbooks.grantSentinelAutomationRole = $true; $script:S.InMemory['flag:grant'] = $true }
    if ($Flags['content-hub']) { $s.intake.contentHub = $true }
    if ($Flags['inactive']) { $s.abstract.active = $false }
    if ($Flags['parameters-file']) {
        # An ARM parameters file for one template item (--piece ITEM): every value goes in pieceParameters.ITEM.
        if (-not $Flags['piece']) { throw [System.ArgumentException]::new('--parameters-file needs --piece ITEM.') }
        $pf = Get-Content -LiteralPath $Flags['parameters-file'] -Raw | ConvertFrom-Json -Depth 50
        $pp = if ($pf.PSObject.Properties['parameters']) { $pf.parameters } else { $pf }
        # Values keep their JSON type (an array stays an array, an object an object); a null value, a Key Vault reference
        # and a secret-named parameter are left out, so no secret reaches the settings file.
        $piece = [string]$Flags['piece']
        if ($piece -notmatch '^[A-Za-z0-9_-]+$') { throw [System.ArgumentException]::new("--piece takes an item id (got '$piece').") }
        if (-not $s.pieceParameters.Contains($piece)) { $s.pieceParameters[$piece] = [ordered]@{} }
        $pieceItem = $script:S.Manifest.items | Where-Object id -EQ $piece | Select-Object -First 1
        $secure = @(if ($pieceItem -and $pieceItem.PSObject.Properties['params']) { @($pieceItem.params) | Where-Object { $_.type -in 'securestring', 'secureObject' } | ForEach-Object name })
        foreach ($x in $pp.PSObject.Properties) {
            $raw = $x.Value
            if ($null -ne $raw -and $raw -is [System.Management.Automation.PSCustomObject] -and $raw.PSObject.Properties['reference']) { Write-AbsCheck "--parameters-file: $($x.Name) is a Key Vault reference; left out."; continue }
            $val = if ($null -ne $raw -and $raw -is [System.Management.Automation.PSCustomObject] -and $raw.PSObject.Properties['value']) { $raw.value } else { $raw }
            if ($null -eq $val) { Write-AbsCheck "--parameters-file: $($x.Name) has no value; left out."; continue }
            if ($x.Name -in $script:SecureParams -or $x.Name -in $secure -or $x.Name -match '(?i)(secret|password|apikey|token)') { Write-AbsCheck "--parameters-file: $($x.Name) looks like a secret; left out (secrets go in Key Vault)."; continue }
            $s.pieceParameters[$piece][$x.Name] = if ($val -is [System.Management.Automation.PSCustomObject]) { ConvertTo-AbsOrdered $val } else { $val }
        }
    }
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
    $s.LogLevel = if ($Flags['debug']) { 'debug' } elseif ($Flags['verbose']) { 'verbose' } else { 'normal' }
    $s.Transcript = [bool]$Flags['transcript']
    if ($Flags['banner']) { if ($Flags['banner'] -notin 'compact', 'default', 'full') { throw '--banner is compact, default or full.' }; $s.Banner = $Flags['banner'] }
    if ($Flags['width']) { $s.Width = [int]$Flags['width'] }
    if ($Flags['defender']) { $s.InMemory['flag:defender'] = $true }
    if ($Flags['insight']) { $s.InMemory['flag:insight'] = [string]$Flags['insight'] }
    if ($Flags['src-ip']) { $s.InMemory['flag:src-ip'] = [string]$Flags['src-ip'] }
    if ($Flags['start']) { $s.InMemory['flag:start'] = ([string]$Flags['start']).ToLowerInvariant() }
    if ($Flags['input-file']) { foreach ($l in (Get-Content -LiteralPath $Flags['input-file'])) { $s.Input.Enqueue($l) } }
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
    # The manifest read above is the latest at the base: no second download for the update check.
    if (-not $s.NoUpdateCheck -and (Test-AbsIsUrl $base)) {
        # A release base: the newest release tag says whether there is an update. Another address: its manifest's version.
        $l = if (Get-AbsBaseTag $base) { (Get-AbsLatestRelease) -replace '^abstract-sentinel-v', '' } else { [string]$s.Manifest.version }
        if ($l -and (Test-AbsNewer $l $script:AbsVersion)) { $s.UpdateAvailable = $l }
    }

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
    'automation-grant' = @('Get-AbsAutomationGrantStatus', 'Install-AbsAutomationGrant', 'Remove-AbsAutomationGrant')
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
        'destination-fields' { return (Export-AbsDestinationSheet) }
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
    $rules = @($s.intake.dataCollectionRuleName) + @(@(Get-AbsList $all) | Where-Object { $_.PSObject.Properties['tags'] -and $_.tags -and $_.tags.PSObject.Properties['abstract-lane-family'] } | ForEach-Object name)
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
            if ($sec -eq 'discovery' -and $act -eq 'deploy') { Connect-AbsAzure | Out-Null; return (Invoke-AbsDiscoveryDeploy) }
            if ($sec -eq 'discovery' -and $act -eq 'report') { return (Get-AbsDiscoveryReport) }
            if ($sec -eq 'discovery' -and $act -eq 'remove' -and -not $f['items']) { return (Remove-AbsDiscoveryAzure) }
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
        'diagnose' { if ($P.Action -eq 'bundle') { return [bool](Export-AbsDiagnosticBundle) }; return (Invoke-AbsDiagnose) }
        'bundle' { return [bool](Export-AbsDiagnosticBundle) }
        'routing' { Connect-AbsAzure | Out-Null; Show-AbsRouting -Measure; return (-not (Test-AbsFallbackStores)) }
        'versions' { Connect-AbsAzure | Out-Null; [void](Show-AbsVersions); return $true }
        'uninstall' { return (Remove-AbsStacks -Tables:([bool]$f['tables'])) }
        'browse' {
            Connect-AbsAzure | Out-Null
            $kind = if ($P.Action) { $P.Action } else { '' }
            if (-not $script:Kinds.Contains($kind)) { throw [System.ArgumentException]::new("browse takes one of: $(@($script:Kinds.Keys) -join ', ').") }
            if ($script:S.NonInteractive) { Write-AbsTable -Rows @(Get-AbsKindList -Kind $kind) -Columns 'name', 'resourceGroup', 'location', 'id'; return $true }
            # Main menu from a screen of browse opens the main menu, as it says; Quit and Back end the command.
            $toMain = $false
            try { [void](Select-AbsResource -Kind $kind) } catch { if (-not (Test-AbsNav $_)) { throw }; $toMain = Test-AbsNav $_ 'main' }
            if ($toMain -and -not $script:S.NonInteractive) { Show-AbsMenu }
            return $true
        }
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
$script:ItemKinds = @{ 'resource-group' = 'resource-group'; workspace = 'workspace'; sentinel = 'sentinel'; keyvault = 'keyvault'; app = 'app'
    'managed-identity' = 'managed-identity'; intake = 'dcr'; 'playbook-connector' = 'api-connection' }
function Show-AbsSectionMenu {
    [CmdletBinding()]
    param([string]$Section)
    $label = $script:Sections[$Section].label
    Enter-AbsScreen "$($script:Sections[$Section].key). $label"
    try {
        while ($true) {
            $items = @(Get-AbsItem -Section $Section)
            $choices = @($items | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.label)  [$($_.id)]" } })
            $choices += [pscustomobject]@{ value = '__status__'; label = 'Status of everything in this section'; key = 'A' }
            $pick = Show-AbsScreen -Title "$($script:Sections[$Section].key). $label" -Choices $choices -Help "Pick an item to view, create, update or delete it. A shows the status of every item here."
            if ($pick -eq '__back__') { return }
            try {
                if ($pick -eq '__status__') { Connect-AbsAzure | Out-Null; [void](Invoke-AbsItems -Items $items -Action 'status'); continue }
                Show-AbsItemMenu -Item (Get-AbsItem -Id $pick)
            } catch { if (Test-AbsNav $_) { throw }; if ($_.Exception -is [System.OperationCanceledException] -or (Test-AbsNoTerminalError $_)) { throw }; Write-AbsFail $_.Exception.Message; Add-AbsStep $Section $pick 'menu' 'failed' $_.Exception.Message }
        }
    } finally { Exit-AbsScreen }
}
function Show-AbsItemMenu {
    # One item: View, Create (install), Update or modify, Delete (with what depends on it), and the Azure pick list.
    [CmdletBinding()]
    param([object]$Item)
    Enter-AbsScreen $Item.label
    try {
        while ($true) {
            if ($Item.kind -eq 'action') {
                $acts = @([pscustomobject]@{ value = 'run'; label = 'Run'; key = 'R' }, [pscustomobject]@{ value = 'view'; label = 'View what it does'; key = 'V' })
            } else {
                $acts = @([pscustomobject]@{ value = 'view'; label = 'View (what it is and its status now)'; key = 'V' }
                    [pscustomobject]@{ value = 'install'; label = 'Create (install, after a preview)'; key = 'C' }
                    [pscustomobject]@{ value = 'update'; label = 'Update or modify (after a preview)'; key = 'E' }
                    [pscustomobject]@{ value = 'remove'; label = 'Delete (shows what it removes and keeps, then asks)'; key = 'D' })
                if ($script:ItemKinds.ContainsKey($Item.id)) { $acts += [pscustomobject]@{ value = 'pick'; label = "Pick from what exists in Azure ($($script:Kinds[$script:ItemKinds[$Item.id]].Label.ToLowerInvariant())s)"; key = 'P' } }
                if ($Item.id -in 'intake', 'solution' -or $Item.group -in 'vendor', 'family') { $acts += [pscustomobject]@{ value = 'routing'; label = 'Where events go (fallback table)'; key = 'F' } }
            }
            $a = Show-AbsScreen -Title $Item.label -Choices $acts -Help "$($Item.what) Needs: $($Item.needs)"
            switch ($a) {
                '__back__' { return }
                'view' {
                    $st = Get-AbsItemStatus $Item
                    Write-AbsPanel -Title $Item.label -Rows ([ordered]@{ What = $Item.what; Needs = $Item.needs; Status = "$($st.State). $($st.Detail)"; Id = $Item.id })
                }
                'pick' { Connect-AbsAzure | Out-Null; [void](Select-AbsResource -Kind $script:ItemKinds[$Item.id] -Choose) }
                'routing' { Show-AbsRouting -Measure }
                default { [void](Invoke-AbsItem -Item $Item -Action $a) }
            }
        }
    } finally { Exit-AbsScreen }
}
function Show-AbsSettingsMenu {
    # Every setting, each with a pick list of what exists where Azure has one. Saved with W from any screen.
    [CmdletBinding()]
    param()
    $s = $script:S.Settings
    Enter-AbsScreen 'Settings'
    try {
        while ($true) {
            $fb = Get-AbsFallbackChoice (Get-AbsEffectiveFallback $s)
            $rows = @(
                [pscustomobject]@{ value = 'subscription'; label = "Subscription          $(if ($script:S.Account) { $script:S.Account.SubscriptionName } else { $s.subscriptionId })" }
                [pscustomobject]@{ value = 'resource-group'; label = "Resource group        $($s.resourceGroup)" }
                [pscustomobject]@{ value = 'region'; label = "Region                $($s.location)" }
                [pscustomobject]@{ value = 'workspace'; label = "Workspace             $($s.workspace.name)$(if ($s.workspace.create) { ' (create)' })" }
                [pscustomobject]@{ value = 'dce'; label = "Data Collection Endpoint  $($s.intake.dataCollectionEndpointName)" }
                [pscustomobject]@{ value = 'dcr'; label = "Data Collection Rule  $($s.intake.dataCollectionRuleName)" }
                [pscustomobject]@{ value = 'vendors'; label = "Vendor tables         $(if (@($s.intake.vendors).Count) { @($s.intake.vendors) -join ', ' } else { 'none' })" }
                [pscustomobject]@{ value = 'families'; label = "Family rules          $(if (@($s.intake.families).Count) { @($s.intake.families) -join ', ' } else { 'none' })" }
                [pscustomobject]@{ value = 'fallback'; label = "Fallback table        $(if ($fb) { $fb.label } else { '-' })" }
                [pscustomobject]@{ value = 'asim'; label = "ASIM tables           $(if (@($s.intake.asim).Count) { @($s.intake.asim) -join ', ' } else { 'none' })" }
                [pscustomobject]@{ value = 'lake'; label = "Lake table            $(if ($s.intake.lakeTable) { "$($s.intake.lakeTable): $(@($s.intake.lakeCategories) -join ', ')" } else { 'off' })" }
                [pscustomobject]@{ value = 'choice'; label = "Full deployment sets up  $($s.content.choice)" }
                [pscustomobject]@{ value = 'install'; label = "Install as            $(if ($s.install.mode -eq 'incremental') { 'plain deployments' } else { 'two deployment stacks (data, content)' })" }
                [pscustomobject]@{ value = 'keyvault'; label = "Key Vault             $($s.keyVault.name)" }
                [pscustomobject]@{ value = 'app'; label = "Abstract app          $($s.identity.appName) $($s.identity.clientId)" }
                [pscustomobject]@{ value = 'abstract'; label = "Abstract account      $($s.abstract.vendorAccountId)  destination $(Get-AbsDestinationBaseName)" }
                [pscustomobject]@{ value = 'load'; label = 'Load a settings file'; key = 'L' }
                [pscustomobject]@{ value = 'save'; label = "Save the settings file ($(if ($script:S.SettingsPath) { $script:S.SettingsPath } else { 'not saved yet' }))"; key = 'V' }
                [pscustomobject]@{ value = 'export-arm'; label = 'Export an ARM parameters file for the full template'; key = 'X' }
                [pscustomobject]@{ value = 'import-arm'; label = 'Import an ARM parameters file'; key = 'I' }
                [pscustomobject]@{ value = 'show'; label = 'Show the settings as JSON'; key = 'J' })
            $pick = Show-AbsScreen -Title 'Settings' -Choices $rows -Help 'Pick a setting to change it; where Azure has a list, it shows what exists with Create new. The settings file holds choices and names, never a secret. W saves it from any screen.'
            if ($pick -eq '__back__') { return }
            try {
                switch ($pick) {
                    { $_ -in 'subscription', 'resource-group', 'workspace', 'dce', 'dcr', 'keyvault', 'app' } { Connect-AbsAzure | Out-Null; [void](Select-AbsResource -Kind $pick -ResourceGroup $(if ($pick -in 'dce', 'dcr') { $s.resourceGroup } else { '' }) -Choose) }
                    'region' { Connect-AbsAzure | Out-Null; $r = Select-AbsRegion -ResourceType 'Microsoft.OperationalInsights/workspaces' -Default $s.location; if ($r) { $s.location = $r } }
                    'vendors' {
                        Write-AbsInfo $script:S.Manifest.form.texts.nativeVendors
                        $s.intake.vendors = Select-AbsMany 'Vendor tables' @($script:S.Manifest.form.vendors | ForEach-Object { [pscustomobject]@{ value = $_.option; label = "$($_.label) -> $(@($_.tables) -join ', ')" } }) @($s.intake.vendors)
                        foreach ($v in @($s.intake.vendors)) { $row = $script:S.Manifest.form.vendors | Where-Object option -EQ $v; if ($row.familyOnly -and $row.family -notin @($s.intake.families)) { $s.intake.families = @($s.intake.families) + $row.family; Write-AbsInfo "$($row.label) runs on its family rule: added family $($row.family)." } }
                    }
                    'families' { Write-AbsInfo $script:S.Manifest.form.texts.laneFamilies; $s.intake.families = Select-AbsMany 'Families with their own rule' @($script:S.Manifest.form.families | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @($s.intake.families) }
                    'fallback' { Read-AbsFallbackChoice }
                    'asim' { $s.intake.asim = Select-AbsMany 'Microsoft ASIM tables to write' @($script:S.Manifest.form.asim | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @($s.intake.asim) }
                    'lake' {
                        if (Read-AbsYesNo 'Send some event categories to a lake table' ([bool]$s.intake.lakeTable)) {
                            $s.intake.lakeTable = Read-AbsValue 'Lake table (ends in _CL)' ($(if ($s.intake.lakeTable) { $s.intake.lakeTable } else { 'AbstractLake_CL' })) '^[A-Za-z][A-Za-z0-9_]{0,40}_CL$' 'Letters, digits and _, ending in _CL.'
                            $s.intake.lakeCategories = Select-AbsMany 'Categories for the lake' @($script:S.Manifest.form.lake | ForEach-Object { [pscustomobject]@{ value = $_.id; label = "$($_.id): $($_.text)" } }) @($s.intake.lakeCategories)
                        } else { $s.intake.lakeTable = ''; $s.intake.lakeCategories = @() }
                    }
                    'choice' { $c = Show-AbsScreen -Title 'What the full deployment sets up' -Choices @($script:S.Manifest.form.choices | ForEach-Object { [pscustomobject]@{ value = $_.value; label = "$($_.label): $($_.text)" } }); if ($c -ne '__back__') { $s.content.choice = $c } }
                    'install' { $c = Show-AbsScreen -Title 'Install the full template as' -Choices @([pscustomobject]@{ value = 'stacks'; label = 'Two deployment stacks, data and content: a part you turn off stays in Azure, listed as kept; Remove items deletes it' }, [pscustomobject]@{ value = 'incremental'; label = 'Plain deployments (nothing is removed by a later install)' }); if ($c -ne '__back__') { $s.install.mode = $c } }
                    'abstract' {
                        $s.abstract.vendorAccountId = Read-AbsValue 'Abstract vendor account ID' $s.abstract.vendorAccountId '^[A-Za-z0-9_-]{0,64}$' 'Letters, digits, - and _.'
                        $s.abstract.destinationName = Read-AbsValue 'Name of the destination in Abstract (each family rule adds -<family>)' (Get-AbsDestinationBaseName) '^[^"\\]{1,100}$' 'Up to 100 characters, no quotes.'
                    }
                    'load' { $p = Read-AbsValue 'Settings file' './abstract-sentinel.settings.json'; $script:S.Settings = Import-AbsSettings $p; $s = $script:S.Settings; $script:S.SettingsPath = $p; $script:S.Account = $null; Write-AbsOk "Loaded $p" }
                    'save' { $p = Read-AbsValue 'Save to' ($(if ($script:S.SettingsPath) { $script:S.SettingsPath } else { './abstract-sentinel.settings.json' })); $script:S.SettingsPath = $p; Save-AbsSettingsNow }
                    'export-arm' { $p = Read-AbsValue 'ARM parameters file' 'abstract-sentinel.parameters.json'; [void](Export-AbsArmParameters -Settings $s -Path $p); Write-AbsOk "Wrote $p" }
                    'import-arm' { $p = Read-AbsValue 'ARM parameters file to import' 'abstract-sentinel.parameters.json'; $r = Import-AbsArmParameters -Settings $s -Path $p; if ($r.IgnoredSecrets) { Write-AbsCheck "Ignored secret parameter(s): $($r.IgnoredSecrets -join ', ')" }; Write-AbsOk "Imported $p (W saves it)" }
                    'show' { Write-AbsOut ($s | ConvertTo-Json -Depth 20) }
                }
            } catch { if (Test-AbsNav $_) { throw }; if (Test-AbsNoTerminalError $_) { throw }; Write-AbsFail $_.Exception.Message }
        }
    } finally { Exit-AbsScreen }
}
function Show-AbsBrowseMenu {
    [CmdletBinding()]
    param()
    Enter-AbsScreen 'Azure resources'
    try {
        while ($true) {
            $c = @($script:Kinds.Keys | ForEach-Object { [pscustomobject]@{ value = $_; label = $script:Kinds[$_].Label } })
            $c += [pscustomobject]@{ value = '__tree__'; label = "The resource group as a tree ($($script:S.Settings.resourceGroup))"; key = 'T' }
            $k = Show-AbsScreen -Title 'Azure resources' -Choices $c -Help 'Lists what exists, from Azure Resource Graph, with Create new, View, Update and Delete.'
            if ($k -eq '__back__') { return }
            Connect-AbsAzure | Out-Null
            if ($k -eq '__tree__') { if ($script:S.Settings.resourceGroup) { Show-AbsTree -ResourceGroup $script:S.Settings.resourceGroup } else { Write-AbsCheck 'No resource group in the settings yet.' }; continue }
            [void](Select-AbsResource -Kind $k)
        }
    } finally { Exit-AbsScreen }
}
function Get-AbsInstalledItemRows {
    # The rows of Get-AbsVersions for items this tool can remove. Get-AbsVersions returns its rows as one array (return , $rows):
    # assigned first, so the pipe below sees each row, not the array.
    [CmdletBinding()]
    param()
    $all = Get-AbsVersions
    return @(@($all) | Where-Object { $_.item -ne 'content package' })
}
function Invoke-AbsVersionsMenu {
    # Menu V: the table, then the items with an update, offered together. Show-AbsVersions returns its rows as one array
    # (return , $old): taken as it is, never wrapped again with @(), which made one element of the whole array and named
    # the array's indexer instead of the items.
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $old = Show-AbsVersions
    $names = @(@($old) | ForEach-Object { $_.item })
    if ($names.Count -and (Read-AbsYesNo "Update these items now ($($names -join ', '))" $false)) { [void](Invoke-AbsItems -Items @($names | ForEach-Object { Get-AbsItem -Id $_ }) -Action 'update') }
}
function Show-AbsMenu {
    [CmdletBinding()]
    param()
    try { Connect-AbsAzure | Out-Null } catch { Write-AbsLog "not signed in yet: $($_.Exception.Message)" }
    [Console]::Out.WriteLine('')
    Show-AbsHeader
    $script:S.Nav.Clear(); $script:S.Nav.Add('Main menu')
    $start = [string]$script:S.InMemory['flag:start']
    if ($start) {
        $script:S.InMemory['flag:start'] = ''
        if (-not $script:Sections.Contains($start)) { Write-AbsCheck "--start takes a section: $(@($script:Sections.Keys) -join ', ')." }
        else { try { Show-AbsSectionMenu $start } catch { if (Test-AbsNav $_ 'quit') { return }; if (Test-AbsNoTerminalError $_) { throw }; if (-not (Test-AbsNav $_)) { Write-AbsFail $_.Exception.Message } } }
    }
    while ($true) {
        $entries = @(foreach ($k in $script:Sections.Keys) { if ($k -ne 'settings') { [pscustomobject]@{ value = $k; key = $script:Sections[$k].key; label = $script:Sections[$k].label } } })
        $entries += [pscustomobject]@{ value = 'browse'; key = 'A'; label = 'Azure resources (pick lists, create, view, update, delete)' }
        $entries += [pscustomobject]@{ value = 'routing'; key = 'F'; label = 'Where events go (fallback table) and the volume effect' }
        $entries += [pscustomobject]@{ value = 'versions'; key = 'V'; label = 'Installed versus the latest, and update these items' }
        $entries += [pscustomobject]@{ value = 'remove-items'; key = 'Z'; label = 'Remove items (a re-run never removes anything; this does, after a preview)' }
        $entries += [pscustomobject]@{ value = 'diagnose'; key = 'D'; label = 'Diagnose (read-only)' }
        $entries += [pscustomobject]@{ value = 'bundle'; key = 'X'; label = 'Copy a diagnostic bundle (zip for support)' }
        $entries += [pscustomobject]@{ value = 'reports'; key = 'R'; label = 'Reports' }
        $entries += [pscustomobject]@{ value = 'update'; key = 'U'; label = "Update this tool$(if ($script:S.UpdateAvailable) { " (version $($script:S.UpdateAvailable) is available)" })" }
        try {
            $pick = Show-AbsScreen -Title 'Main menu' -Choices $entries -Root -Default 0 -Help 'Numbers 1 to 9 are the sections in the order a setup goes. S opens Settings and W saves them from any screen.'
            switch ($pick) {
                'setup' {
                    Enter-AbsScreen '1. Setup checks'
                    try { $a = Show-AbsScreen -Title '1. Setup checks' -Choices @([pscustomobject]@{ value = 'status'; label = 'Check' }, [pscustomobject]@{ value = 'install'; label = 'Install what is missing (pinned versions)' }); if ($a -ne '__back__') { [void](Invoke-AbsSetup -Action $a) } } finally { Exit-AbsScreen }
                }
                'diagnose' { [void](Invoke-AbsDiagnose) }
                'bundle' { [void](Export-AbsDiagnosticBundle) }
                'routing' { Show-AbsRouting -Measure }
                'versions' { Invoke-AbsVersionsMenu }
                'browse' { Show-AbsBrowseMenu }
                'remove-items' {
                    Connect-AbsAzure | Out-Null
                    $inst = @(Get-AbsInstalledItemRows)
                    if (-not $inst.Count) { Write-AbsInfo 'Nothing of this solution is installed in this resource group.'; continue }
                    Write-AbsInfo 'A re-run of the installer never removes an item you turned off: it stays, with your edits and tuning. Pick the items to delete now; each shows what goes, and asks.'
                    $pickIds = @(Select-AbsMany 'Items to remove' @($inst | ForEach-Object { [pscustomobject]@{ value = $_.item; label = "$($_.item) ($($_.installed))" } }) @())
                    if ($pickIds.Count) { [void](Invoke-AbsItems -Items @($pickIds | ForEach-Object { Get-AbsItem -Id $_ }) -Action 'remove') }
                }
                'reports' { Show-AbsReports }
                'update' { [void](Update-AbsSentinelTool) }
                default { Show-AbsSectionMenu $pick }
            }
        } catch {
            if (Test-AbsNav $_ 'quit') { return }
            if (Test-AbsNav $_ 'main') { $script:S.Nav.Clear(); $script:S.Nav.Add('Main menu'); continue }
            if ($_.Exception -is [System.OperationCanceledException] -or (Test-AbsNoTerminalError $_)) { throw }
            Write-AbsFail $_.Exception.Message; Add-AbsStep 'menu' 'main' 'menu' 'failed' $_.Exception.Message
        }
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
    # Any error a step writes stops the run with exit code 1 (it was non-terminating before, so a run could print errors and
    # exit 0). Steps that expect a failure say so with -ErrorAction SilentlyContinue or try/catch.
    $ErrorActionPreference = 'Stop'
    # The outer finally runs on Ctrl+C too: a transcript left in the temporary folder is stopped and deleted.
    try {
    try {
        Set-AbsFromFlags -Flags $p.Flags -Params $p.Params
        # Flags are this run's overrides: only a change the run itself makes (the menu, settings commands) is saved.
        $script:S.InMemory['settings-at-start'] = ($script:S.Settings | ConvertTo-Json -Depth 20 -Compress)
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
    $changed = $script:S.InMemory.ContainsKey('settings-at-start') -and (($script:S.Settings | ConvertTo-Json -Depth 20 -Compress) -ne $script:S.InMemory['settings-at-start'])
    # Saved only when this run changed a setting, and never by a preview.
    if ($script:S.SettingsPath -and $script:S.Settings -and $cmd -notin 'list' -and $changed -and -not $script:S.WhatIf) {
        try { Export-AbsSettings -Settings $script:S.Settings -Path $script:S.SettingsPath } catch { Write-AbsLog "settings not saved: $($_.Exception.Message)" }
    }
    $rep = Complete-AbsRun
    if ($rep -and $cmd -notin 'list') { [Console]::Out.WriteLine(('{0}Report: {1}{2}' -f (Get-AbsColour 'dim'), $rep.Html, (Get-AbsColour 'off'))) }
    if ($PassThru) { return $code }
    } finally { Clear-AbsTranscript }
}
Set-Alias -Name 'abstract-sentinel' -Value Invoke-AbstractSentinel
Export-ModuleMember -Function Invoke-AbstractSentinel -Alias 'abstract-sentinel'
