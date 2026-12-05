
# =====================================================================================================================
# 5. Data intake, 6. Content, 7. Playbooks, and every other template item: one install, update, remove and status for
# every template in the manifest. Install and update run Azure's what-if first, then deploy the same file.
# =====================================================================================================================
function Get-AbsDeploymentPath([object]$Item) { "$(Get-AbsRgPath)/providers/Microsoft.Resources/deployments/$($Item.deployment)?api-version=2021-04-01" }

function Get-AbsTemplateStatus {
    [CmdletBinding()]
    param([object]$Item)
    $d = Get-AbsArm (Get-AbsDeploymentPath $Item)
    if (-not $d) { return [pscustomobject]@{ State = 'not installed'; Detail = 'no deployment record'; Deployment = $null } }
    $p = $d.properties
    if ($p.provisioningState -ne 'Succeeded') { return [pscustomobject]@{ State = 'failed'; Detail = "last deployment $($p.provisioningState) at $($p.timestamp)"; Deployment = $d } }
    $want = Get-AbsTemplateHash $Item
    $same = $want -and $p.PSObject.Properties['templateHash'] -and $p.templateHash -eq $want
    $state = if (-not $want) { 'installed' } elseif ($same) { 'installed' } else { 'update available' }
    $detail = "deployed $($p.timestamp)" + $(if ($state -eq 'update available') { ', a newer template is in the catalog' } elseif ($want) { ', same template as the catalog' } else { '' })
    return [pscustomobject]@{ State = $state; Detail = $detail; Deployment = $d }
}

function Get-AbsWorkspaceRegion {
    $w = $null
    try { $w = Get-AbsWorkspace } catch { $w = $null }
    if ($w) { return $w.location }
    return ''
}
function Get-AbsItemParameters {
    # The parameters an item's template needs, from the settings; anything else is asked for or taken from its default.
    [CmdletBinding()]
    [OutputType([hashtable])]
    param([object]$Item)
    $s = $script:S.Settings
    $region = Get-AbsWorkspaceRegion
    if ($Item.group -eq 'full') {
        $choice = switch ($Item.id) { 'intake' { 'dataplane' } 'content' { 'content' } default { '' } }
        $P = ConvertTo-AbsSolutionParameters -Settings $s -Choice $choice -WorkspaceRegion $region
        if ($Item.id -eq 'content') { $P.deployPlaybooks = $false }
        if ($Item.id -ne 'content' -and -not $region -and -not $s.workspace.create) { throw "Workspace $($s.workspace.name) does not exist. Install it before this (4. Workspace), or set workspace.create in the settings." }
        return $P
    }
    $over = @{}
    if ($s.pieceParameters -and $s.pieceParameters.Contains($Item.id)) { foreach ($k in $s.pieceParameters[$Item.id].Keys) { $over[$k] = $s.pieceParameters[$Item.id][$k] } }
    $P = @{}
    foreach ($prm in $Item.params) {
        $n = $prm.name; $val = $null
        switch ($n) {
            { $_ -in 'workspace', 'workspaceName' } { $val = $s.workspace.name }
            { $_ -in 'location', 'workspaceLocation' } { if ($region) { $val = $region } }
            'tags' { $val = @{ $script:TagKey = $script:TagValue } }
            { $_ -in 'parserNativeVendors', 'enabledNativeVendors' } { $val = @($s.intake.vendors) }
            'parserReadsAsim' { $val = [bool](@($s.intake.asim | Where-Object { $_ -and $_ -ne 'none' }).Count) }
            'principalId' { $val = $s.identity.objectId }
            'dataCollectionEndpointName' { $val = $s.intake.dataCollectionEndpointName }
            { $_ -in 'mainRuleName', 'dataCollectionRuleName' } { $val = $s.intake.dataCollectionRuleName }
            'abstractVendorAccountId' { $val = $s.abstract.vendorAccountId }
            'abstractBaseUrl' { $val = $s.abstract.baseUrl }
            'keyVaultSecretUri' { if ($s.keyVault.name) { $val = Get-AbsPlaybookKeyUri } }
            'lookbackHours' { $val = [int]$s.playbooks.lookbackHours }
            'enableRule' { $val = [bool]$s.content.enableRules }
            'destinationName' { $val = $s.abstract.destinationName }
            'abstractClientId' { $val = $s.identity.clientId }
            'apiKeyVaultName' { $val = $s.keyVault.name }
            'apiKeySecretName' { $val = $s.keyVault.apiKeySecretName }
            'clientSecretVaultName' { $val = $s.keyVault.name }
            'clientSecretName' { $val = $s.keyVault.clientSecretName }
            'abstractIntegrationId' { $val = $s.abstract.integrationId }
            'abstractDestinationActive' { $val = [bool]$s.abstract.active }
            'oktaDomain' { $val = $null }
            'days' { $val = [int]$s.discovery.days }
            'assignSubscriptionReader' { $val = [bool]$s.discovery.subscriptionReader }
            'workspaceResourceGroup' { if ($s.discovery.workspaceResourceGroup) { $val = $s.discovery.workspaceResourceGroup } }
        }
        if ($over.ContainsKey($n)) { $val = $over[$n]; if ($prm.type -eq 'bool' -and $val -is [string]) { $val = $val -eq 'true' } }
        if (($null -eq $val -or ($val -is [string] -and $val -eq '')) -and $prm.required -and $prm.type -ne 'securestring') {
            if ($script:S.NonInteractive) { throw "The $($Item.id) template needs $n ($($prm.description)). Set pieceParameters.$($Item.id).$n in the settings, or run the menu." }
            Write-AbsInfo $prm.description
            $val = if ($prm.type -eq 'bool') { Read-AbsYesNo $n $false } else { Read-AbsValue $n '' '^[^"\\]+$' 'Quotes and backslashes are not allowed.' }
        }
        if ($null -ne $val -and -not ($val -is [string] -and $val -eq '')) { $P[$n] = $val }
    }
    return $P
}
function Test-AbsRuleNameFree {
    # A vendor or family rule replaces a rule of the same name: refuse one this solution did not make.
    [CmdletBinding()]
    param([object]$Item, [hashtable]$Parameters)
    if ($Item.group -notin 'vendor', 'family') { return $true }
    $rn = if ($Parameters.ContainsKey('name')) { $Parameters.name } else { ($Item.params | Where-Object name -EQ 'name').default }
    $r = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionRules/$rn`?api-version=2023-03-11"
    if ($r -and -not ($r.PSObject.Properties['tags'] -and $r.tags -and $r.tags.PSObject.Properties['abstract-lane-family'])) {
        Write-AbsFail "A Data Collection Rule named $rn exists and was not made by Abstract: deploying would replace it. Choose another name in pieceParameters.$($Item.id).name."
        return $false
    }
    $dce = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionEndpoints/$($script:S.Settings.intake.dataCollectionEndpointName)?api-version=2023-03-11"
    if (-not $dce) { Write-AbsFail "No Data Collection Endpoint $($script:S.Settings.intake.dataCollectionEndpointName) in the resource group. Install Data collection before this (5. Data intake)."; return $false }
    return $true
}
function Show-AbsWhatIf([object[]]$Changes) {
    Write-AbsHeading 'Preview (Azure what-if): nothing has changed yet'
    $groups = $Changes | Group-Object ChangeType
    foreach ($g in $groups) { Write-AbsOut ('  {0,-10} {1}' -f $g.Name, $g.Count) }
    foreach ($c in ($Changes | Where-Object ChangeType -In 'Create', 'Modify', 'Delete' | Select-Object -First 40)) {
        Write-AbsOut ('    {0,-7} {1}' -f $c.ChangeType, ($c.ResourceId -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', ''))
    }
    $more = @($Changes | Where-Object ChangeType -In 'Create', 'Modify', 'Delete').Count - 40
    if ($more -gt 0) { Write-AbsOut "    ...and $more more (all in the log)"; foreach ($c in $Changes) { Write-AbsLog "what-if $($c.ChangeType) $($c.ResourceId)" } }
}
function Install-AbsTemplateItem {
    [CmdletBinding()]
    param([object]$Item, [string]$Action = 'install')
    if (-not (Initialize-AbsResourceGroup)) { return $false }
    $s = $script:S.Settings
    if ($Action -eq 'update') {
        $st = Get-AbsTemplateStatus $Item
        if ($st.State -eq 'not installed') { Write-AbsCheck "$($Item.label) is not installed; nothing to update. Install it instead."; Add-AbsStep $Item.section $Item.id 'update' 'skipped' 'not installed'; return $true }
        Write-AbsInfo "Installed: $($st.Detail)"
    }
    $P = Get-AbsItemParameters $Item
    if (-not (Test-AbsRuleNameFree $Item $P)) { Add-AbsStep $Item.section $Item.id $Action 'failed' 'rule name taken or no endpoint'; return $false }
    $file = Get-AbsTemplateFile $Item
    Write-AbsHeading "$($Item.label)"
    Write-AbsInfo $Item.what
    Write-AbsInfo "Needs: $($Item.needs)"
    Write-AbsInfo "Template $($Item.template) (sha256 $($Item.sha256.Substring(0, 12))...), deployment $($Item.deployment), engine $(Get-AbsEngineLabel)"
    try { $changes = Invoke-AbsTemplatePreview -ResourceGroup $s.resourceGroup -Name $Item.deployment -TemplateFile $file -Parameters $P }
    catch { Write-AbsFail "Azure refused the preview: $($_.Exception.Message)"; Add-AbsStep $Item.section $Item.id $Action 'failed' "what-if: $($_.Exception.Message)"; return $false }
    Show-AbsWhatIf $changes
    if ($script:S.WhatIf) { Add-AbsStep $Item.section $Item.id $Action 'preview' (($changes | Group-Object ChangeType | ForEach-Object { "$($_.Name) $($_.Count)" }) -join ', '); Write-AbsCheck 'Preview (--what-if): nothing changed.'; return $true }
    if (-not (Confirm-AbsChange "$Action $($Item.label) in $($s.resourceGroup)")) { Add-AbsStep $Item.section $Item.id $Action 'skipped' 'not confirmed'; return $false }
    Write-AbsInfo 'Deploying. A piece takes a few minutes; the full template up to about 25 on a new workspace.'
    $started = Get-Date
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $r = Invoke-AbsTemplateDeploy -ResourceGroup $s.resourceGroup -Name $Item.deployment -TemplateFile $file -Parameters $P
        if ($r.State -eq 'Succeeded') { break }
        if ($attempt -eq 1 -and "$($r.Error)" -match 'InvalidOutputTable') {
            Write-AbsCheck 'Microsoft Sentinel has not created its tables yet on this new workspace. Waiting 3 minutes, then deploying again (a rerun changes nothing that already succeeded).'
            Start-Sleep -Seconds 180; continue
        }
        break
    }
    $secs = [int]((Get-Date) - $started).TotalSeconds
    if ($r.State -ne 'Succeeded') {
        Write-AbsFail "The deployment failed after $secs s: $($r.Error)"
        Write-AbsInfo "In the portal: $($s.resourceGroup), Deployments, $($Item.deployment). Fix what it names and run update."
        Add-AbsStep $Item.section $Item.id $Action 'failed' $r.Error
        return $false
    }
    Write-AbsOk "$($Item.label): deployment $($Item.deployment) succeeded in $secs s"
    foreach ($k in 'workspaceName', 'dataCollectionEndpointUrl', 'dataCollectionRuleImmutableId', 'logStreamName', 'dataCollectionRuleName', 'workbookId', 'abstractAppClientId') {
        if ($r.Outputs.ContainsKey($k) -and $r.Outputs[$k]) { Write-AbsOut ('    {0,-30} {1}' -f $k, $r.Outputs[$k]) }
    }
    $script:S.InMemory["outputs:$($Item.id)"] = $r.Outputs
    Add-AbsCreated 'deployment' ($(Get-AbsDeploymentPath $Item) -replace '\?.*$', '') $Item.deployment
    Add-AbsStep $Item.section $Item.id $Action 'changed' ("template sha256 {0}; {1}; {2} s" -f $Item.sha256, (($changes | Group-Object ChangeType | ForEach-Object { "$($_.Name) $($_.Count)" }) -join ', '), $secs)
    return $true
}
function Get-AbsOutputResource {
    # The resources a deployment made, with those of its nested deployments.
    [CmdletBinding()]
    param([object]$Deployment, [int]$Depth = 0)
    $out = [System.Collections.Generic.List[string]]::new()
    foreach ($o in @($Deployment.properties.outputResources)) {
        if (-not $o -or -not $o.id) { continue }
        $out.Add($o.id)
        if ((Get-AbsResourceType $o.id) -eq 'Microsoft.Resources/deployments' -and $Depth -lt 3) {
            $n = Get-AbsArm "$($o.id)?api-version=2021-04-01"
            if ($n) { foreach ($x in (Get-AbsOutputResource $n ($Depth + 1))) { $out.Add($x) } }
        }
    }
    return , @($out | Select-Object -Unique)
}
function Select-AbsOwned {
    # The resources an item owns, from what its deployment made, in delete order.
    [CmdletBinding()]
    param([object]$Item, [string[]]$Ids)
    $keep = foreach ($id in $Ids) {
        $t = Get-AbsResourceType $id
        $leaf = ($id -split '/')[-1]
        foreach ($rule in $Item.own) {
            if ($t -ne $rule.type) { continue }
            if ($rule.PSObject.Properties['prefix'] -and -not $leaf.StartsWith($rule.prefix)) { continue }
            if ($rule.PSObject.Properties['name'] -and $leaf -ne $rule.name) { continue }
            if ($rule.PSObject.Properties['notName'] -and $leaf -eq $rule.notName) { continue }
            $id; break
        }
    }
    $order = @($script:S.Manifest.deleteOrder)
    return , @($keep | Select-Object -Unique | Sort-Object { $i = [array]::IndexOf($order, (Get-AbsResourceType $_)); if ($i -lt 0) { 99 } else { $i } })
}
function Remove-AbsTemplateItem {
    [CmdletBinding()]
    param([object]$Item)
    Connect-AbsAzure | Out-Null
    $st = Get-AbsTemplateStatus $Item
    if ($st.State -eq 'not installed') { Write-AbsOk "$($Item.label): no deployment record, nothing to remove."; Add-AbsStep $Item.section $Item.id 'remove' 'ok' 'not installed'; return $true }
    $ids = Get-AbsOutputResource $st.Deployment
    $own = Select-AbsOwned $Item $ids
    $present = @($own | Where-Object { Get-AbsArm "$_`?api-version=$(Get-AbsApiVersion (Get-AbsResourceType $_))" })
    $shared = @($ids | Where-Object { $_ -notin $own -and (Get-AbsResourceType $_) -ne 'Microsoft.Resources/deployments' })
    $lines = @($present | ForEach-Object { 'Delete  ' + ($_ -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', '') })
    $lines += "Delete  the deployment record $($Item.deployment) (the history entry, not a resource)"
    if ($shared) { $lines += @($shared | ForEach-Object { 'Keep    ' + ($_ -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', '') + '  (shared, or data)' }) }
    Show-AbsPlan $lines "Preview: removing $($Item.label)"
    if (-not (Confirm-AbsChange "delete $($present.Count) resource(s) of $($Item.label)")) { Add-AbsStep $Item.section $Item.id 'remove' 'skipped' 'not confirmed'; return $false }
    $failed = 0
    foreach ($id in $present) {
        $t = Get-AbsResourceType $id
        $r = Invoke-AbsRest -Method DELETE -Path "$id`?api-version=$(Get-AbsApiVersion $t)" -Wait
        if ($r.Status -ge 300 -and $r.Status -ne 404) { $failed++; Write-AbsFail "Could not delete $id ($($r.Status))"; Write-AbsLog $r.Text }
        else { Add-AbsRemoved $t $id }
    }
    $d = Invoke-AbsRest -Method DELETE -Path (Get-AbsDeploymentPath $Item) -Wait
    if ($d.Status -lt 300) { Add-AbsRemoved 'deployment' $Item.deployment }
    $res = if ($failed) { 'failed' } else { 'changed' }
    Add-AbsStep $Item.section $Item.id 'remove' $res "$($present.Count - $failed) of $($present.Count) deleted"
    if (-not $failed) { Write-AbsOk "Removed $($Item.label): $($present.Count) resource(s)" }
    return (-not $failed)
}

function Get-AbsPlaybookKeyUri {
    # The secret URI a playbook piece takes. The piece reads the key through a Key Vault reference at deployment time, so a
    # vault that lacks the secret, or has Azure Resource Manager for template deployment off, would fail the whole install.
    # Then the URI is left empty: the playbook installs and only comments that no key is set, and this says how to fix it.
    [CmdletBinding()]
    [OutputType([string])]
    param()
    $s = $script:S.Settings
    $v = Get-AbsArm "$(Get-AbsVaultPath)?api-version=2023-07-01"
    if (-not $v) { Write-AbsCheck "Key Vault $($s.keyVault.name) is not in $($s.resourceGroup): the playbooks install without the API key. Install the Key Vault item, then update the playbooks."; return '' }
    if (-not $v.properties.enabledForTemplateDeployment) { Write-AbsCheck "Key Vault $($v.name) has Azure Resource Manager for template deployment off: the playbooks install without the API key. Turn it on (Access configuration), then update the playbooks."; return '' }
    if (-not (Get-AbsArm "$(Get-AbsVaultPath)/secrets/$($s.keyVault.apiKeySecretName)?api-version=2023-07-01")) { Write-AbsCheck "Key Vault $($v.name) has no secret $($s.keyVault.apiKeySecretName): the playbooks install without the API key. Store it (8. Abstract, Abstract API key), then update the playbooks."; return '' }
    return "https://$($s.keyVault.name).vault.azure.net/secrets/$($s.keyVault.apiKeySecretName)"
}
