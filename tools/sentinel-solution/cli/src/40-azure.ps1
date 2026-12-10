
# =====================================================================================================================
# 1. Setup checks, the resource group, 3. Identity, 4. Workspace and the Key Vault. These are REST calls with the
# engine's token; each one shows its plan (the what-if for a REST change) and asks before it changes anything.
# =====================================================================================================================
function Get-AbsRgPath {
    $s = $script:S.Settings
    if (-not $s.resourceGroup) { throw 'No resource group in the settings. Choose 4 (Workspace) or pass --resource-group NAME.' }
    return "/subscriptions/$($script:S.Account.SubscriptionId)/resourceGroups/$($s.resourceGroup)"
}
function Get-AbsTagged([object]$Obj) {
    return ($Obj -and $Obj.PSObject.Properties['tags'] -and $Obj.tags -and $Obj.tags.PSObject.Properties[$script:TagKey] -and $Obj.tags.$script:TagKey -eq $script:TagValue)
}
function Show-AbsPlan {
    # The what-if of a REST change: what would be created, changed or deleted.
    [CmdletBinding()]
    param([string[]]$Lines, [string]$Title = 'Preview (what-if)')
    Write-AbsHeading $Title
    foreach ($l in $Lines) { Write-AbsOut "  $l" }
}
function Initialize-AbsResourceGroup {
    # The resource group exists, or is created (tagged) after a preview and a yes.
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $s = $script:S.Settings
    if (-not $s.resourceGroup) {
        $s.resourceGroup = Read-AbsValue 'Resource group' 'abstract-sentinel' '^[-\w\._\(\)]{1,90}$' 'Use up to 90 letters, digits, - _ . ( )'
    }
    if ($s.resourceGroup -in @(Get-AbsProtectedGroups)) { throw "$($s.resourceGroup) is read-only for this tool (ABSTRACT_SENTINEL_PROTECTED_GROUPS)." }
    $rg = Get-AbsArm "$(Get-AbsRgPath)?api-version=2021-04-01"
    if ($rg) { if (-not $s.location) { $s.location = $rg.location }; return $rg }
    Show-AbsPlan @("Create  resource group $($s.resourceGroup) in $($s.location), tag $($script:TagKey)=$($script:TagValue)")
    if (-not (Confirm-AbsChange "create the resource group $($s.resourceGroup)")) { Add-AbsStep 'workspace' 'resource-group' 'install' 'skipped'; return $null }
    $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsRgPath)?api-version=2021-04-01" -Body @{ location = $s.location; tags = @{ $script:TagKey = $script:TagValue } }
    if ($r.Status -ge 300) { throw "Azure refused the resource group: $($r.Text)" }
    Add-AbsCreated 'resourceGroup' (Get-AbsRgPath) $s.resourceGroup
    Add-AbsStep 'workspace' 'resource-group' 'install' 'changed' "created $($s.resourceGroup)"
    Write-AbsOk "Created resource group $($s.resourceGroup)"
    return $r.Json
}

function Get-AbsResourceGroupStatus {
    $rg = Get-AbsArm "$(Get-AbsRgPath)?api-version=2021-04-01"
    if (-not $rg) { return [pscustomobject]@{ State = 'not installed'; Detail = "no resource group $($script:S.Settings.resourceGroup)" } }
    return [pscustomobject]@{ State = 'installed'; Detail = "$($rg.name) in $($rg.location)$(if (Get-AbsTagged $rg) { ', created by this tool' })" }
}
function Install-AbsResourceGroup {
    [CmdletBinding()]
    param()
    $existed = [bool](Get-AbsArm "$(Get-AbsRgPath)?api-version=2021-04-01")
    $rg = Initialize-AbsResourceGroup
    if ($existed) { Write-AbsOk "Resource group $($script:S.Settings.resourceGroup) is there; it is used as it is."; Add-AbsStep 'workspace' 'resource-group' 'install' 'ok' 'existing' }
    return [bool]$rg
}
function Remove-AbsResourceGroup {
    [CmdletBinding()]
    param()
    $rg = Get-AbsArm "$(Get-AbsRgPath)?api-version=2021-04-01"
    if (-not $rg) { Write-AbsOk 'No resource group to remove.'; return $true }
    if (-not (Get-AbsTagged $rg)) { Write-AbsCheck "Resource group $($rg.name) was not created by this tool; it stays."; Add-AbsStep 'workspace' 'resource-group' 'remove' 'skipped' 'not created by this tool'; return $true }
    $res = Get-AbsArm "$(Get-AbsRgPath)/resources?api-version=2021-04-01"
    $lines = @("Delete  resource group $($rg.name) and everything in it:") + @(@(Get-AbsList $res) | ForEach-Object { "          $($_.type) $($_.name)" })
    Show-AbsPlan $lines
    if (-not (Confirm-AbsChange "delete the resource group $($rg.name) and everything in it")) { Add-AbsStep 'workspace' 'resource-group' 'remove' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsRgPath)?api-version=2021-04-01" -Wait
    $ok = $r.Status -lt 300
    if ($ok) { Add-AbsRemoved 'resourceGroup' (Get-AbsRgPath) }
    Add-AbsStep 'workspace' 'resource-group' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) "$($rg.name), $(@(Get-AbsList $res).Count) resource(s), HTTP $($r.Status)"
    if ($ok) { Write-AbsOk "Deleted resource group $($rg.name)" }
    return $ok
}

# ---------------------------------------------------------------------------------------------------------------------
# 1. Setup checks
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsSetupStatus {
    [CmdletBinding()]
    param()
    $rows = [System.Collections.Generic.List[object]]::new()
    $ps = $PSVersionTable.PSVersion
    $rows.Add([pscustomobject]@{ Id = 'powershell'; Kind = 'runtime'; Name = 'PowerShell'; Want = '7.2 or later (7.4 for the full-screen menu)'; Have = "$ps"; State = $(if ($ps -ge [version]'7.2') { 'ok' } else { 'missing' }) })
    $azv = ''
    if (Test-AbsCommand az) { $r = Invoke-AbsAzCli @('version', '-o', 'json'); if ($r.ExitCode -eq 0) { $azv = ($r.Out | ConvertFrom-Json).'azure-cli' } }
    $rows.Add([pscustomobject]@{ Id = 'azure-cli'; Kind = 'runtime'; Name = 'Azure CLI'; Want = 'any (the default engine)'; Have = $azv; State = $(if ($azv) { 'ok' } elseif ($script:S.Engine -eq 'cli') { 'missing' } else { 'optional' }) })
    foreach ($m in $script:S.Manifest.pins.modules) {
        $have = @(Get-Module -ListAvailable -Name $m.name | Sort-Object Version -Descending)
        $exact = $have | Where-Object { $_.Version -eq [version]$m.version } | Select-Object -First 1
        $needed = ($m.for -eq 'az' -and $script:S.Engine -eq 'az') -or $m.for -eq 'menu'
        $tooOld = $m.PSObject.Properties['minimumPowerShell'] -and $ps -lt [version]$m.minimumPowerShell
        $state = if ($exact) { 'ok' } elseif ($tooOld) { 'not-possible' } elseif ($have) { 'other-version' } elseif ($needed) { 'missing' } else { 'optional' }
        $rows.Add([pscustomobject]@{ Id = $m.name; Kind = 'module'; Name = $m.name; Want = $m.version; Have = (@($have | ForEach-Object { "$($_.Version)" }) -join ', '); State = $state; Why = $m.why })
    }
    foreach ($x in $script:S.Manifest.pins.azExtensions) {
        $v = ''
        if (Test-AbsCommand az) { $r = Invoke-AbsAzCli @('extension', 'show', '--name', $x.name, '--query', 'version', '-o', 'tsv'); if ($r.ExitCode -eq 0) { $v = $r.Out } }
        $state = if ($v -eq $x.version) { 'ok' } elseif ($v) { 'other-version' } elseif ($script:S.Engine -eq 'cli') { 'missing' } else { 'optional' }
        $rows.Add([pscustomobject]@{ Id = $x.name; Kind = 'az-extension'; Name = "az extension $($x.name)"; Want = $x.version; Have = $v; State = $state; Why = $x.why })
    }
    return , $rows.ToArray()
}
function Get-AbsAccessStatus {
    # Resource providers and the signed-in account's roles. Reported, never granted.
    [CmdletBinding()]
    param()
    $rows = [System.Collections.Generic.List[object]]::new()
    $sub = $script:S.Account.SubscriptionId
    $prov = Invoke-AbsRest -Method GET -Path "/subscriptions/$sub/providers?api-version=2021-04-01&`$select=namespace,registrationState"
    foreach ($p in $script:S.Manifest.providers) {
        $st = @($prov.Json.value | Where-Object { $_.namespace -eq $p } | ForEach-Object registrationState) | Select-Object -First 1
        $rows.Add([pscustomobject]@{ Id = $p; Kind = 'provider'; Name = "Resource provider $p"; Want = 'Registered'; Have = "$st"; State = $(if ($st -eq 'Registered') { 'ok' } else { 'missing' }) })
    }
    $scope = if ($script:S.Settings.resourceGroup) { "/subscriptions/$sub/resourceGroups/$($script:S.Settings.resourceGroup)" } else { "/subscriptions/$sub" }
    $me = Invoke-AbsRest -Method GET -Path '/v1.0/me?$select=id' -Resource graph
    $roles = @()
    if ($me.Status -eq 200) {
        $ra = Invoke-AbsRest -Method GET -Path "$scope/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&`$filter=assignedTo('$($me.Json.id)')"
        $defs = @{}
        foreach ($a in @(Get-AbsList $ra.Json)) {
            $d = $a.properties.roleDefinitionId
            if (-not $defs.ContainsKey($d)) { $defs[$d] = (Get-AbsArm "$d`?api-version=2022-04-01").properties.roleName }
            $roles += $defs[$d]
        }
        $roles = @($roles | Sort-Object -Unique)
        $enough = ('Owner' -in $roles) -or ('Contributor' -in $roles -and ('User Access Administrator' -in $roles -or 'Role Based Access Control Administrator' -in $roles))
        $rows.Add([pscustomobject]@{ Id = 'roles'; Kind = 'role'; Name = "Your roles on $scope"; Want = 'Owner, or Contributor and User Access Administrator'; Have = ($roles -join ', '); State = $(if ($enough) { 'ok' } elseif ('Contributor' -in $roles) { 'partial' } else { 'missing' }) })
    } else {
        $rows.Add([pscustomobject]@{ Id = 'roles'; Kind = 'role'; Name = 'Your roles'; Want = 'Owner, or Contributor and User Access Administrator'; Have = 'could not read (a guest or a service principal)'; State = 'unknown' })
    }
    return , $rows.ToArray()
}
function Show-AbsRows([object[]]$Rows) {
    foreach ($r in $Rows) {
        $line = '{0,-48} want {1,-12} have {2}' -f $r.Name, $r.Want, $(if ($r.Have) { $r.Have } else { '-' })
        switch ($r.State) { 'ok' { Write-AbsOk $line } { $_ -in 'optional' } { Write-AbsInfo "optional  $line" } default { Write-AbsCheck "$($r.State)  $line" } }
    }
}
function Invoke-AbsSetup {
    [CmdletBinding()]
    param([ValidateSet('status', 'install', 'update')][string]$Action = 'status', [AllowNull()][string[]]$Only = @())
    $Only = @($Only | Where-Object { $_ })   # the command line passes $null for no --items (an empty list unrolls to $null)
    Write-AbsHeading '1. Setup checks'
    $rows = Get-AbsSetupStatus
    Show-AbsRows $rows
    $acc = @()
    try { Connect-AbsAzure | Out-Null; $acc = Get-AbsAccessStatus; Show-AbsRows $acc } catch { Write-AbsCheck "Azure: $($_.Exception.Message)" }
    $missingRoles = @($acc | Where-Object { $_.Kind -eq 'role' -and $_.State -ne 'ok' })
    if ($missingRoles) { Write-AbsInfo 'This tool never grants roles. Ask your Azure administrator for the roles named above on the resource group.' }
    Add-AbsStep 'setup' 'checks' 'status' $(if (@($rows + $acc | Where-Object State -In 'missing', 'other-version', 'partial').Count) { 'warning' } else { 'ok' }) ("{0} checks" -f ($rows.Count + $acc.Count))
    if ($Action -eq 'status') { return , @($rows + $acc) }
    $todo = @($rows + $acc | Where-Object { $_.State -in 'missing', 'other-version' -or ($_.State -eq 'optional' -and $Only -contains $_.Id) } |
            Where-Object { -not $Only.Count -or $Only -contains $_.Id -or $Only -contains 'all' } | Where-Object Kind -In 'module', 'az-extension', 'provider')
    if (-not $todo) { Write-AbsOk 'Nothing to install.'; return , @($rows + $acc) }
    $plan = @($todo | ForEach-Object {
            $row = $_
            switch ($row.Kind) {
                'module' { "Install  PowerShell module $($row.Name) $($row.Want) for this user (PSGallery)" }
                'az-extension' { "Install  Azure CLI extension $($row.Id) $($row.Want)" }
                'provider' { "Register resource provider $($row.Id) on the subscription" }
            } })
    Show-AbsPlan $plan
    if (-not (Confirm-AbsChange ("{0} setup item(s)" -f $todo.Count))) { Add-AbsStep 'setup' 'install' $Action 'skipped'; return , @($rows + $acc) }
    foreach ($t in $todo) {
        try {
            switch ($t.Kind) {
                'module' { Install-Module -Name $t.Name -RequiredVersion $t.Want -Scope CurrentUser -Repository PSGallery -Force -AllowClobber -ErrorAction Stop -WarningAction SilentlyContinue }
                'az-extension' { $r = Invoke-AbsAzCli @('extension', 'add', '--name', $t.Id, '--version', $t.Want, '--upgrade', '--yes'); if ($r.ExitCode -ne 0) { throw $r.Err } }
                'provider' { $r = Invoke-AbsRest -Method POST -Path "/subscriptions/$($script:S.Account.SubscriptionId)/providers/$($t.Id)/register?api-version=2021-04-01"; if ($r.Status -ge 300) { throw $r.Text } }
            }
            Write-AbsOk "$($t.Name) $($t.Want)"
            Add-AbsStep 'setup' $t.Id 'install' 'changed' "$($t.Kind) $($t.Want)"
        } catch { Write-AbsFail "$($t.Name): $($_.Exception.Message)"; Add-AbsStep 'setup' $t.Id 'install' 'failed' $_.Exception.Message }
    }
    return , @(Get-AbsSetupStatus)
}

# ---------------------------------------------------------------------------------------------------------------------
# 4. Workspace and Microsoft Sentinel
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsWorkspacePath {
    $n = $script:S.Settings.workspace.name
    if (-not $n) { throw 'No workspace in the settings. Choose 4 (Workspace) or pass --workspace NAME.' }
    return "$(Get-AbsRgPath)/providers/Microsoft.OperationalInsights/workspaces/$n"
}
function Get-AbsWorkspace { Get-AbsArm "$(Get-AbsWorkspacePath)?api-version=2023-09-01" }
function Select-AbsWorkspace {
    # Interactive: pick a workspace in the resource group, or name a new one.
    [CmdletBinding()]
    param()
    $s = $script:S.Settings
    if ($s.workspace.name -or $script:S.NonInteractive) { return }
    $list = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.OperationalInsights/workspaces?api-version=2023-09-01"
    $choices = @(@(Get-AbsList $list) | ForEach-Object { [pscustomobject]@{ value = $_.name; label = "$($_.name) ($($_.location))" } })
    $choices += [pscustomobject]@{ value = '__new__'; label = 'Create a new workspace' }
    $pick = Select-AbsOne 'Workspace' $choices 1
    if ($pick -eq '__new__') { $s.workspace.create = $true; $s.workspace.name = Read-AbsValue 'Name of the new workspace' 'abstract-sentinel-ws' '^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$' 'Use 4 to 63 letters, digits or hyphens.' }
    else { $s.workspace.create = $false; $s.workspace.name = $pick }
}
function Get-AbsWorkspaceStatus {
    $w = Get-AbsWorkspace
    if (-not $w) { return [pscustomobject]@{ State = 'not installed'; Detail = "no workspace $($script:S.Settings.workspace.name) in $($script:S.Settings.resourceGroup)" } }
    $tag = if (Get-AbsTagged $w) { ', created by this tool' } else { '' }
    return [pscustomobject]@{ State = 'installed'; Detail = "$($w.name) in $($w.location), retention $($w.properties.retentionInDays) days$tag" }
}
function Install-AbsWorkspace {
    [CmdletBinding()]
    param()
    if (-not (Initialize-AbsResourceGroup)) { return $false }
    Select-AbsWorkspace
    $s = $script:S.Settings
    $w = Get-AbsWorkspace
    if ($w) { Write-AbsOk "Workspace $($w.name) ($($w.location)) is there; it is used as it is."; Add-AbsStep 'workspace' 'workspace' 'install' 'ok' 'existing'; return $true }
    Show-AbsPlan @("Create  Log Analytics workspace $($s.workspace.name) in $($s.location), pay-as-you-go, retention $($s.workspace.retentionDays) days, tag $($script:TagKey)")
    if (-not (Confirm-AbsChange "create the workspace $($s.workspace.name)")) { Add-AbsStep 'workspace' 'workspace' 'install' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsWorkspacePath)?api-version=2023-09-01" -Body @{ location = $s.location; tags = @{ $script:TagKey = $script:TagValue }; properties = @{ sku = @{ name = 'PerGB2018' }; retentionInDays = [int]$s.workspace.retentionDays } }
    if ($r.Status -ge 300) { Add-AbsStep 'workspace' 'workspace' 'install' 'failed' $r.Text; Write-AbsFail "Azure refused the workspace: $($r.Text)"; return $false }
    for ($i = 0; $i -lt 30; $i++) { $w = Get-AbsWorkspace; if ($w -and $w.properties.provisioningState -eq 'Succeeded') { break }; Start-Sleep -Seconds 5 }
    $s.workspace.create = $false
    Add-AbsCreated 'workspace' (Get-AbsWorkspacePath) $s.workspace.name
    Add-AbsStep 'workspace' 'workspace' 'install' 'changed' "created $($s.workspace.name)"
    Write-AbsOk "Created workspace $($s.workspace.name)"
    return $true
}
function Remove-AbsWorkspace {
    [CmdletBinding()]
    param()
    $w = Get-AbsWorkspace
    if (-not $w) { Write-AbsOk 'No workspace to remove.'; return $true }
    if (-not (Get-AbsTagged $w)) { Write-AbsCheck "Workspace $($w.name) was not created by this tool; it stays."; Add-AbsStep 'workspace' 'workspace' 'remove' 'skipped' 'not created by this tool'; return $true }
    Show-AbsPlan @("Delete  workspace $($w.name) and all of its data, permanently (no 14-day recovery)")
    if (-not (Confirm-AbsChange "delete the workspace $($w.name) permanently")) { Add-AbsStep 'workspace' 'workspace' 'remove' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsWorkspacePath)?api-version=2023-09-01&force=true" -Wait
    if ($r.Status -ge 300) { Add-AbsStep 'workspace' 'workspace' 'remove' 'failed' $r.Text; return $false }
    Add-AbsRemoved 'workspace' (Get-AbsWorkspacePath)
    Add-AbsStep 'workspace' 'workspace' 'remove' 'changed' $w.name
    Write-AbsOk "Deleted workspace $($w.name)"
    return $true
}
function Get-AbsSentinelStatus {
    $w = Get-AbsWorkspace
    if (-not $w) { return [pscustomobject]@{ State = 'not installed'; Detail = 'no workspace yet' } }
    $on = Get-AbsArm "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-09-01"
    if ($on) { return [pscustomobject]@{ State = 'installed'; Detail = "Microsoft Sentinel is on for $($w.name)" } }
    return [pscustomobject]@{ State = 'not installed'; Detail = "Microsoft Sentinel is off for $($w.name)" }
}
function Install-AbsSentinel {
    [CmdletBinding()]
    param()
    $st = Get-AbsSentinelStatus
    if ($st.State -eq 'installed') { Write-AbsOk $st.Detail; Add-AbsStep 'workspace' 'sentinel' 'install' 'ok' 'already on'; return $true }
    if (-not (Get-AbsWorkspace)) { Write-AbsFail 'Install the workspace before this (4. Workspace).'; return $false }
    Show-AbsPlan @("Turn on  Microsoft Sentinel for workspace $($script:S.Settings.workspace.name)")
    if (-not (Confirm-AbsChange 'turn on Microsoft Sentinel')) { Add-AbsStep 'workspace' 'sentinel' 'install' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-09-01" -Body @{ properties = @{} }
    if ($r.Status -ge 300) { Add-AbsStep 'workspace' 'sentinel' 'install' 'failed' $r.Text; Write-AbsFail "Azure refused: $($r.Text)"; return $false }
    Add-AbsCreated 'sentinelOnboarding' "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/onboardingStates/default"
    Add-AbsStep 'workspace' 'sentinel' 'install' 'changed' 'Microsoft Sentinel on'
    Write-AbsOk 'Microsoft Sentinel is on. It creates its tables over the next few minutes.'
    return $true
}
function Remove-AbsSentinel {
    [CmdletBinding()]
    param()
    $w = Get-AbsWorkspace
    if (-not $w -or -not (Get-AbsTagged $w)) { Write-AbsCheck 'Microsoft Sentinel stays on: this tool turns it off on a workspace it created, never on yours.'; Add-AbsStep 'workspace' 'sentinel' 'remove' 'skipped'; return $true }
    Show-AbsPlan @("Turn off  Microsoft Sentinel for workspace $($w.name)")
    if (-not (Confirm-AbsChange 'turn off Microsoft Sentinel')) { return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-09-01"
    $ok = $r.Status -lt 300
    Add-AbsStep 'workspace' 'sentinel' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) $r.Text
    return $ok
}

# ---------------------------------------------------------------------------------------------------------------------
# Key Vault (Azure RBAC). Secrets are written through Azure Resource Manager, which needs Contributor on the vault and no
# data-plane role; reading one back needs Key Vault Secrets User, which this tool reports and never grants.
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsVaultPath {
    $n = $script:S.Settings.keyVault.name
    if (-not $n) { throw 'No Key Vault in the settings. Install the Key Vault item (7. Playbooks) or set keyVault.name.' }
    return "$(Get-AbsRgPath)/providers/Microsoft.KeyVault/vaults/$n"
}
function Get-AbsVaultStatus {
    if (-not $script:S.Settings.keyVault.name) { return [pscustomobject]@{ State = 'not installed'; Detail = 'no Key Vault named in the settings' } }
    $v = Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01"
    if (-not $v) { return [pscustomobject]@{ State = 'not installed'; Detail = "no Key Vault $($script:S.Settings.keyVault.name)" } }
    $sec = Get-AbsArm "$(Get-AbsVaultPath)/secrets?api-version=2023-07-01"
    $names = @(@(Get-AbsList $sec) | ForEach-Object name)
    return [pscustomobject]@{ State = 'installed'; Detail = "$($v.name), secrets: $(if ($names) { $names -join ', ' } else { 'none' })$(if (Get-AbsTagged $v) { ', created by this tool' })" }
}
function Install-AbsVault {
    [CmdletBinding()]
    param()
    if (-not (Initialize-AbsResourceGroup)) { return $false }
    $s = $script:S.Settings
    if (-not $s.keyVault.name) {
        $seed = ([guid]::NewGuid().ToString('n')).Substring(0, 8)
        $s.keyVault.name = Read-AbsValue 'Key Vault name (3-24 letters, digits, hyphens; unique in Azure)' "abs-sentinel-$seed" '^[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]$' 'Use 3 to 24 letters, digits or hyphens, starting with a letter.'
    }
    $v = Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01"
    if ($v) {
        # The playbook pieces set the API key on each playbook's Abstract connection through a Key Vault reference, which
        # needs Azure Resource Manager for template deployment on the vault.
        if (-not $v.properties.enabledForTemplateDeployment) {
            if (Get-AbsTagged $v) {
                $pr = Invoke-AbsRest -Method PATCH -Path "$(Get-AbsVaultPath)?api-version=2023-07-01" -Body @{ properties = @{ enabledForTemplateDeployment = $true } } -Wait
                if ($pr.Status -ge 300) { Write-AbsFail "Azure refused template deployment access on $($v.name): $($pr.Text)"; Add-AbsStep 'playbooks' 'keyvault' 'install' 'failed' 'template deployment access refused'; return $false }
                Write-AbsOk "Key Vault $($v.name): turned on Azure Resource Manager for template deployment, so the playbooks get the API key."
            } else {
                Write-AbsCheck "Key Vault $($v.name) has Azure Resource Manager for template deployment off: the playbooks cannot get the API key from it. Turn it on in the vault's Access configuration."
            }
        }
        Write-AbsOk "Key Vault $($v.name) is there; it is used as it is."; Add-AbsStep 'playbooks' 'keyvault' 'install' 'ok' 'existing'; return $true
    }
    $chk = Invoke-AbsRest -Method POST -Path "/subscriptions/$($script:S.Account.SubscriptionId)/providers/Microsoft.KeyVault/checkNameAvailability?api-version=2023-07-01" -Body @{ name = $s.keyVault.name; type = 'Microsoft.KeyVault/vaults' }
    if ($chk.Status -eq 200 -and -not $chk.Json.nameAvailable) { Write-AbsFail "The Key Vault name $($s.keyVault.name) is taken ($($chk.Json.reason)). Choose another name."; Add-AbsStep 'playbooks' 'keyvault' 'install' 'failed' 'name taken'; return $false }
    Show-AbsPlan @("Create  Key Vault $($s.keyVault.name) in $($s.location): Azure RBAC, soft delete 7 days, template deployment access (for the playbooks' API key), tag $($script:TagKey)")
    if (-not (Confirm-AbsChange "create the Key Vault $($s.keyVault.name)")) { Add-AbsStep 'playbooks' 'keyvault' 'install' 'skipped'; return $false }
    $body = @{ location = $s.location; tags = @{ $script:TagKey = $script:TagValue }; properties = @{ tenantId = $script:S.Account.TenantId; sku = @{ family = 'A'; name = 'standard' }; enableRbacAuthorization = $true; enableSoftDelete = $true; softDeleteRetentionInDays = 7; enabledForTemplateDeployment = $true } }
    $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsVaultPath)?api-version=2023-07-01" -Body $body -Wait
    if ($r.Status -ge 300) { Add-AbsStep 'playbooks' 'keyvault' 'install' 'failed' $r.Text; Write-AbsFail "Azure refused the Key Vault: $($r.Text)"; return $false }
    Add-AbsCreated 'keyVault' (Get-AbsVaultPath) $s.keyVault.name
    Add-AbsStep 'playbooks' 'keyvault' 'install' 'changed' "created $($s.keyVault.name)"
    Write-AbsOk "Created Key Vault $($s.keyVault.name)"
    return $true
}
function Remove-AbsVault {
    [CmdletBinding()]
    param()
    if (-not $script:S.Settings.keyVault.name) { Write-AbsOk 'No Key Vault in the settings.'; return $true }
    $v = Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01"
    if (-not $v) { Write-AbsOk 'No Key Vault to remove.'; return $true }
    if (-not (Get-AbsTagged $v)) { Write-AbsCheck "Key Vault $($v.name) was not created by this tool; it stays."; Add-AbsStep 'playbooks' 'keyvault' 'remove' 'skipped' 'not created by this tool'; return $true }
    Show-AbsPlan @("Delete  Key Vault $($v.name) and its secrets", "Purge   the deleted vault, so the name is free and nothing stays recoverable")
    if (-not (Confirm-AbsChange "delete and purge the Key Vault $($v.name)")) { Add-AbsStep 'playbooks' 'keyvault' 'remove' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsVaultPath)?api-version=2023-07-01"
    if ($r.Status -ge 300) { Add-AbsStep 'playbooks' 'keyvault' 'remove' 'failed' $r.Text; return $false }
    Add-AbsRemoved 'keyVault' (Get-AbsVaultPath)
    $p = Invoke-AbsRest -Method POST -Path "/subscriptions/$($script:S.Account.SubscriptionId)/providers/Microsoft.KeyVault/locations/$($v.location)/deletedVaults/$($v.name)/purge?api-version=2023-07-01" -Wait
    $purged = $p.Status -lt 300
    if ($purged) { Add-AbsRemoved 'keyVaultPurge' $v.name }
    Add-AbsStep 'playbooks' 'keyvault' 'remove' $(if ($purged) { 'changed' } else { 'warning' }) $(if ($purged) { 'deleted and purged' } else { "deleted; purge refused: $($p.Text)" })
    Write-AbsOk "Deleted Key Vault $($v.name)$(if ($purged) { ' and purged it' })"
    return $true
}
function Set-AbsVaultSecret {
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Name, [securestring]$Value)
    if (-not $PSCmdlet.ShouldProcess($Name, 'set Key Vault secret')) { return '' }
    $plain = ConvertFrom-AbsSecure $Value
    $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsVaultPath)/secrets/$Name`?api-version=2023-07-01" -Body @{ properties = @{ value = $plain; contentType = 'abstract-sentinel' } }
    $plain = $null
    if ($r.Status -ge 300) { throw "Key Vault refused the secret $Name`: $(Protect-AbsText $r.Text)" }
    return [string]$r.Json.properties.secretUri
}
function Get-AbsVaultSecret {
    # The secret's value through the Key Vault data plane, or $null with the reason logged.
    [CmdletBinding()]
    [OutputType([securestring])]
    param([string]$Name)
    if ($script:S.InMemory.ContainsKey($Name)) { return $script:S.InMemory[$Name] }
    if (-not $script:S.Settings.keyVault.name) { return $null }
    $r = Invoke-AbsRest -Method GET -Path "https://$($script:S.Settings.keyVault.name).vault.azure.net/secrets/$Name`?api-version=7.4" -Resource vault
    if ($r.Status -eq 200 -and $r.Json.value) { $sec = ConvertTo-AbsSecure ([string]$r.Json.value); $script:S.InMemory[$Name] = $sec; return $sec }
    if ($r.Status -eq 403) { Write-AbsCheck "Key Vault would not give this account the secret $Name (HTTP 403). Reading it needs Key Vault Secrets User on the vault; this tool never grants it." }
    return $null
}

# ---------------------------------------------------------------------------------------------------------------------
# 3. Identity: the Entra app Abstract signs in as, and a managed identity
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsApp {
    $s = $script:S.Settings.identity
    if ($s.clientId) {
        $r = Invoke-AbsRest -Method GET -Path "/v1.0/applications(appId='$($s.clientId)')?`$select=id,appId,displayName,tags,notes" -Resource graph
        if ($r.Status -eq 200) { return $r.Json }
        return $null
    }
    if (-not $s.appName) { return $null }
    $f = [uri]::EscapeDataString("displayName eq '$($s.appName -replace "'", "''")'")
    $r = Invoke-AbsRest -Method GET -Path "/v1.0/applications?`$filter=$f&`$select=id,appId,displayName,tags,notes" -Resource graph
    $v = @(Get-AbsList $r.Json)
    if ($v.Count -eq 1) { return $v[0] }
    if ($v.Count -gt 1) { Write-AbsCheck "$($v.Count) Entra apps are named $($s.appName); set identity.clientId in the settings to choose one." }
    return $null
}
function Get-AbsAppStatus {
    $a = Get-AbsApp
    if (-not $a) { return [pscustomobject]@{ State = 'not installed'; Detail = 'no app registration found for the settings' } }
    $sp = Invoke-AbsRest -Method GET -Path "/v1.0/servicePrincipals(appId='$($a.appId)')?`$select=id" -Resource graph
    $mine = @($a.tags) -contains $script:TagValue
    $spText = if ($sp.Status -eq 200) { "service principal $($sp.Json.id)" } else { 'no service principal' }
    return [pscustomobject]@{ State = 'installed'; Detail = "$($a.displayName), client ID $($a.appId), $spText$(if ($mine) { ', created by this tool' })" }
}
function Install-AbsApp {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $s = $script:S.Settings
    $a = Get-AbsApp
    if ($a) {
        $sp = Invoke-AbsRest -Method GET -Path "/v1.0/servicePrincipals(appId='$($a.appId)')?`$select=id" -Resource graph
        $s.identity.clientId = $a.appId
        if ($sp.Status -eq 200) { $s.identity.objectId = $sp.Json.id }
        Write-AbsOk "Using the app $($a.displayName) (client ID $($a.appId)); it is not changed."
        Add-AbsStep 'identity' 'app' 'install' 'ok' "existing $($a.appId)"
        return $true
    }
    $name = Read-AbsValue 'Display name of the new app' $s.identity.appName '^[^"\\]{1,120}$' 'Use up to 120 characters, no quotes.'
    $s.identity.appName = $name
    $where = if ($s.keyVault.name) { "Key Vault $($s.keyVault.name) secret $($s.keyVault.clientSecretName)" } else { 'memory until this run ends, never a file (no Key Vault in the settings)' }
    Show-AbsPlan @("Create  Entra app registration $name, tagged $($script:TagValue)", "Create  its service principal", "Create  a client secret valid 1 year, stored in $where; never shown or written to a file")
    if (-not (Confirm-AbsChange "register the app $name")) { Add-AbsStep 'identity' 'app' 'install' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method POST -Path '/v1.0/applications' -Resource graph -Body @{ displayName = $name; signInAudience = 'AzureADMyOrg'; tags = @($script:TagValue); notes = 'Created by abstract-sentinel for Abstract Security to send data to Microsoft Sentinel.' }
    if ($r.Status -ge 300) { Add-AbsStep 'identity' 'app' 'install' 'failed' $r.Text; Write-AbsFail "Microsoft Graph refused the app: $($r.Text)"; return $false }
    $app = $r.Json
    Add-AbsCreated 'entraApp' $app.id "$name (client ID $($app.appId))"
    $s.identity.clientId = $app.appId; $s.identity.createdByTool = $true
    $sp = $null
    for ($i = 0; $i -lt 6 -and -not $sp; $i++) {
        $x = Invoke-AbsRest -Method POST -Path '/v1.0/servicePrincipals' -Resource graph -Body @{ appId = $app.appId; tags = @($script:TagValue) }
        if ($x.Status -lt 300) { $sp = $x.Json } else { Start-Sleep -Seconds 5 }
    }
    if (-not $sp) { Add-AbsStep 'identity' 'app' 'install' 'failed' 'service principal'; Write-AbsFail 'The service principal was not created.'; return $false }
    $s.identity.objectId = $sp.id
    Add-AbsCreated 'servicePrincipal' $sp.id $name
    $pw = Invoke-AbsRest -Method POST -Path "/v1.0/applications/$($app.id)/addPassword" -Resource graph -Body @{ passwordCredential = @{ displayName = 'abstract-sentinel'; endDateTime = (Get-Date).ToUniversalTime().AddYears(1).ToString('o') } }
    if ($pw.Status -ge 300) { Add-AbsStep 'identity' 'app' 'install' 'failed' 'client secret'; Write-AbsFail 'The client secret was not created.'; return $false }
    $secret = ConvertTo-AbsSecure ([string]$pw.Json.secretText)
    $s.identity.clientSecretKeyId = [string]$pw.Json.keyId
    $pw = $null
    $script:S.InMemory[$s.keyVault.clientSecretName] = $secret
    if ($s.keyVault.name -and (Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01")) {
        $uri = Set-AbsVaultSecret -Name $s.keyVault.clientSecretName -Value $secret
        Write-AbsOk "Client secret stored in Key Vault ($uri)"
        Add-AbsCreated 'keyVaultSecret' "$(Get-AbsVaultPath)/secrets/$($s.keyVault.clientSecretName)" 'client secret'
    } else { Write-AbsCheck 'No Key Vault yet: the client secret is held in memory until this run ends. Install the Key Vault item and run Identity again to keep one.' }
    Add-AbsStep 'identity' 'app' 'install' 'changed' "created $name client ID $($app.appId)"
    Write-AbsOk "Registered $name (client ID $($app.appId), service principal $($sp.id))"
    return $true
}
function Remove-AbsApp {
    [CmdletBinding()]
    param()
    $a = Get-AbsApp
    if (-not $a) { Write-AbsOk 'No app to remove.'; return $true }
    if (@($a.tags) -notcontains $script:TagValue) { Write-AbsCheck "App $($a.displayName) was not created by this tool; it stays."; Add-AbsStep 'identity' 'app' 'remove' 'skipped' 'not created by this tool'; return $true }
    Show-AbsPlan @("Delete  Entra app $($a.displayName) (client ID $($a.appId)) and its service principal", "Delete  it from the deleted items too, so nothing stays recoverable")
    if (-not (Confirm-AbsChange "delete the app $($a.displayName)")) { Add-AbsStep 'identity' 'app' 'remove' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "/v1.0/applications/$($a.id)" -Resource graph
    if ($r.Status -ge 300) { Add-AbsStep 'identity' 'app' 'remove' 'failed' $r.Text; return $false }
    Start-Sleep -Seconds 3
    $p = Invoke-AbsRest -Method DELETE -Path "/v1.0/directory/deletedItems/$($a.id)" -Resource graph
    Add-AbsRemoved 'entraApp' $a.id
    $script:S.Settings.identity.clientId = ''; $script:S.Settings.identity.objectId = ''; $script:S.Settings.identity.createdByTool = $false
    Add-AbsStep 'identity' 'app' 'remove' 'changed' "deleted $($a.appId)$(if ($p.Status -lt 300) { ', permanently' })"
    Write-AbsOk "Deleted app $($a.displayName)"
    return $true
}
function Get-AbsIdentityPath { "$(Get-AbsRgPath)/providers/Microsoft.ManagedIdentity/userAssignedIdentities/$($script:S.Settings.identity.managedIdentityName)" }
function Get-AbsIdentityStatus {
    $m = Get-AbsArm "$(Get-AbsIdentityPath)?api-version=2023-01-31"
    if (-not $m) { return [pscustomobject]@{ State = 'not installed'; Detail = "no managed identity $($script:S.Settings.identity.managedIdentityName)" } }
    return [pscustomobject]@{ State = 'installed'; Detail = "$($m.name), principal $($m.properties.principalId)$(if (Get-AbsTagged $m) { ', created by this tool' })" }
}
function Install-AbsIdentity {
    [CmdletBinding()]
    param()
    if (-not (Initialize-AbsResourceGroup)) { return $false }
    if (Get-AbsArm "$(Get-AbsIdentityPath)?api-version=2023-01-31") { Write-AbsOk 'The managed identity is there.'; Add-AbsStep 'identity' 'managed-identity' 'install' 'ok' 'existing'; return $true }
    $n = $script:S.Settings.identity.managedIdentityName
    Show-AbsPlan @("Create  user-assigned managed identity $n in $($script:S.Settings.location), tag $($script:TagKey); no role is granted to it")
    if (-not (Confirm-AbsChange "create the managed identity $n")) { Add-AbsStep 'identity' 'managed-identity' 'install' 'skipped'; return $false }
    $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsIdentityPath)?api-version=2023-01-31" -Body @{ location = $script:S.Settings.location; tags = @{ $script:TagKey = $script:TagValue } }
    if ($r.Status -ge 300) { Add-AbsStep 'identity' 'managed-identity' 'install' 'failed' $r.Text; return $false }
    Add-AbsCreated 'managedIdentity' (Get-AbsIdentityPath) $n
    Add-AbsStep 'identity' 'managed-identity' 'install' 'changed' "created $n"
    Write-AbsOk "Created managed identity $n (principal $($r.Json.properties.principalId))"
    return $true
}
function Remove-AbsIdentity {
    [CmdletBinding()]
    param()
    $m = Get-AbsArm "$(Get-AbsIdentityPath)?api-version=2023-01-31"
    if (-not $m) { Write-AbsOk 'No managed identity to remove.'; return $true }
    if (-not (Get-AbsTagged $m)) { Write-AbsCheck "$($m.name) was not created by this tool; it stays."; return $true }
    Show-AbsPlan @("Delete  managed identity $($m.name)")
    if (-not (Confirm-AbsChange "delete the managed identity $($m.name)")) { return $false }
    $r = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsIdentityPath)?api-version=2023-01-31"
    $ok = $r.Status -lt 300
    if ($ok) { Add-AbsRemoved 'managedIdentity' (Get-AbsIdentityPath) }
    Add-AbsStep 'identity' 'managed-identity' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) $m.name
    return $ok
}
