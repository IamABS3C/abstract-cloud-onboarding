# =====================================================================================================================
# 9. Discovery inside Azure, as subcommands of this one tool (they replace the template's deploy.sh, scripts/teardown.sh
# and the manual download of the report; scripts/build-report.sh stays: it is the code the template's report deployment
# script runs inside Azure, as payload/run-inventory.ps1 is for the inventory).
#   discovery deploy   the Discovery template in the resource group: a what-if preview, then the deployment (= deploy.sh)
#   discovery report   downloads the run's report.html, prices.json, report.log and inventory.zip from its storage account
#   discovery remove   what teardown.sh did: each discovery identity's role assignments and module records outside the
#                      group, then the discovery resource group itself, after a preview and the group's name typed back
# =====================================================================================================================
function Invoke-AbsDiscoveryDeploy {
    [CmdletBinding()]
    param()
    return (Invoke-AbsItem -Item (Get-AbsItem -Id 'discovery-azure') -Action 'install')
}
function Get-AbsDiscoveryOutputs {
    # The outputs of the last Discovery deployment in the resource group (plain or through this tool).
    [CmdletBinding()]
    param()
    $item = Get-AbsItem -Id 'discovery-azure'
    foreach ($name in @($item.deployment, 'azure-destination-sentinel-discovery')) {
        $d = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Resources/deployments/$name`?api-version=2021-04-01"
        if ($d -and $d.properties.PSObject.Properties['outputs'] -and $d.properties.outputs) {
            $o = @{}; foreach ($x in $d.properties.outputs.PSObject.Properties) { $o[$x.Name] = $x.Value.value }
            return $o
        }
    }
    return $null
}
function Get-AbsDiscoveryReport {
    # The files the in-Azure run wrote, downloaded beside the reports of this tool. Uses the signed-in identity (the template
    # grants the deployer Storage Blob Data Reader on the account by default: grantDeployerBlobRead).
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Connect-AbsAzure | Out-Null
    $o = Get-AbsDiscoveryOutputs
    if (-not $o -or -not $o['storageAccountName']) { Write-AbsFail "No Discovery run in $($script:S.Settings.resourceGroup): run discovery deploy, then this."; Add-AbsStep 'discovery' 'report' 'run' 'failed' 'no run'; return $false }
    $acct = $o['storageAccountName']; $cont = $o['containerName']; $pre = $o['runPrefix']
    $dir = Join-Path (Get-AbsReportDir) "discovery-$($pre -replace '[^\w\-]', '_')"
    if (-not $PSCmdlet.ShouldProcess($dir, 'download the Discovery report')) { return $false }
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $got = 0
    foreach ($f in 'report.html', 'prices.json', 'report.log', 'inventory.zip') {
        $uri = "https://$acct.blob.core.windows.net/$cont/$pre/$f"
        $tok = Get-AbsToken -Resource 'storage'
        $out = Join-Path $dir $f
        try {
            $r = Invoke-WebRequest -Uri $uri -Headers @{ Authorization = "Bearer $tok"; 'x-ms-version' = '2021-08-06' } -OutFile $out -SkipHttpErrorCheck -PassThru -ErrorAction Stop
            if ([int]$r.StatusCode -eq 200) { $got++; Write-AbsOk "$f -> $out" } else { Remove-Item -LiteralPath $out -ErrorAction SilentlyContinue; Write-AbsCheck "${f}: HTTP $($r.StatusCode)" }
        } catch { Write-AbsCheck "${f}: $($_.Exception.Message)" }
    }
    Add-AbsStep 'discovery' 'report' 'run' $(if ($got) { 'changed' } else { 'failed' }) "$got file(s) in $dir"
    if ($got) { Write-AbsInfo "Open $dir/report.html in a browser. In Cloud Shell: download $dir/report.html" }
    return [bool]$got
}
$script:DiscoveryTypes = @('Microsoft.ManagedIdentity/userAssignedIdentities', 'Microsoft.Resources/deploymentScripts',
    'Microsoft.Storage/storageAccounts', 'Microsoft.Insights/workbooks', 'Microsoft.ContainerInstance/containerGroups')
function Remove-AbsDiscoveryAzure {
    # What teardown.sh did. Deleting the group alone would leave the identity's role assignments on the workspace's group
    # and subscription, and its modules' deployment records there.
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Connect-AbsAzure | Out-Null
    $rg = $script:S.Settings.resourceGroup
    $sub = $script:S.Account.SubscriptionId
    $res = Get-AbsArm "$(Get-AbsRgPath)/resources?api-version=2021-04-01"
    if (-not $res) { Write-AbsOk "Resource group $rg does not exist; nothing to remove."; return $true }
    if ($rg -in @(Get-AbsProtectedGroups)) {
        Write-AbsFail "$rg is read-only for this tool (ABSTRACT_SENTINEL_PROTECTED_GROUPS)."
        Add-AbsStep 'discovery' 'remove' 'remove' 'failed' 'protected group'; return $false
    }
    $ids = @(@(Get-AbsList $res) | Where-Object { $_.type -eq 'Microsoft.ManagedIdentity/userAssignedIdentities' -and $_.name -like 'abstract-sentinel-discovery-*' })
    # discovery remove deletes the whole group, so the group must be a Discovery group: a discovery identity in it, and
    # nothing in it that the Discovery template does not create (its deployment scripts add a container group and storage).
    $other = @(@(Get-AbsList $res) | Where-Object { $_.type -notin $script:DiscoveryTypes })
    if (-not $ids -or $other) {
        $why = if (-not $ids) { 'it has no abstract-sentinel-discovery identity' } else { 'it also holds ' + ((@($other | ForEach-Object { "$($_.type)/$($_.name)" }) | Select-Object -First 5) -join ', ') }
        Write-AbsFail "$rg is not a Discovery group ($why): discovery remove deletes the whole group, so it refuses this one."
        Add-AbsStep 'discovery' 'remove' 'remove' 'failed' "not a Discovery group: $why"; return $false
    }
    $plan = @(@(Get-AbsList $res) | ForEach-Object { "Delete  $($_.type)/$($_.name) (with the group)" })
    $work = @()
    foreach ($i in $ids) {
        $full = Get-AbsArm "$($i.id)?api-version=2023-01-31"
        $principal = [string]$full.properties.principalId; $suffix = ($i.name -split '-')[-1]
        $ra = Invoke-AbsRest -Method GET -Path "/subscriptions/$sub/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&`$filter=principalId%20eq%20'$principal'"
        foreach ($a in @(Get-AbsList $ra.Json)) {
            $plan += "Delete  role assignment of $($i.name) on $($a.properties.scope)"
            $work += [pscustomobject]@{ kind = 'role'; id = $a.id }
            if ($a.properties.scope -match '(?i)^/subscriptions/([^/]+)/resourcegroups/([^/]+)$') { $work += [pscustomobject]@{ kind = 'record'; id = "/subscriptions/$($Matches[1])/resourceGroups/$($Matches[2])/providers/Microsoft.Resources/deployments/sentinel-discovery-roles-$suffix" } }
            elseif ($a.properties.scope -match '(?i)^/subscriptions/([^/]+)$') { $work += [pscustomobject]@{ kind = 'record'; id = "/subscriptions/$($Matches[1])/providers/Microsoft.Resources/deployments/sentinel-discovery-reader-$suffix" } }
        }
    }
    $plan += @($work | Where-Object kind -EQ 'record' | Select-Object -ExpandProperty id -Unique | ForEach-Object { "Delete  deployment record $_" })
    $plan += "Delete  resource group $rg (the storage account and every report in it)"
    Show-AbsPlan $plan "Preview: removing the Discovery run in $rg"
    if ($script:S.WhatIf) { Add-AbsStep 'discovery' 'remove' 'remove' 'preview' "$($plan.Count) lines"; return $true }
    if (-not $script:S.NonInteractive -and (Read-AbsValue "Type the group's name ($rg) to delete it, or press Enter to keep it" '') -ne $rg) { Write-AbsInfo 'Kept.'; return $false }
    if (-not (Confirm-AbsChange "delete the Discovery run and resource group $rg")) { return $false }
    if (-not $PSCmdlet.ShouldProcess($rg, 'delete')) { return $false }
    foreach ($w in $work) {
        $v = if ($w.kind -eq 'role') { '2022-04-01' } else { '2021-04-01' }
        $r = Invoke-AbsRest -Method DELETE -Path "$($w.id)?api-version=$v"
        if ($r.Status -lt 300 -or $r.Status -eq 404) { Add-AbsRemoved $w.kind $w.id } else { Write-AbsCheck "$($w.id): $($r.Status)" }
    }
    $g = Invoke-AbsRest -Method DELETE -Path "$(Get-AbsRgPath)?api-version=2021-04-01"
    if ($g.Status -in 200, 202) { Add-AbsRemoved 'resource-group' (Get-AbsRgPath); Write-AbsOk "Deletion of $rg started." ; Add-AbsStep 'discovery' 'remove' 'remove' 'changed' "$($work.Count) role/record item(s), group $rg"; return $true }
    Write-AbsFail "Azure refused the group delete ($($g.Status)): $($g.Text)"; Add-AbsStep 'discovery' 'remove' 'remove' 'failed' $g.Text
    return $false
}
