
# =====================================================================================================================
# 5. Data intake, 6. Content, 7. Playbooks, and every other template item: one install, update, remove and status for
# every template in the manifest. Install and update run Azure's what-if first, then deploy the same file.
# =====================================================================================================================
function Get-AbsDeploymentPath([object]$Item) { "$(Get-AbsRgPath)/providers/Microsoft.Resources/deployments/$($Item.deployment)?api-version=2021-04-01" }

function Get-AbsTemplateStatus {
    [CmdletBinding()]
    param([object]$Item)
    $d = Get-AbsArm (Get-AbsDeploymentPath $Item)
    $how = ''
    if ($script:Stacks.ContainsKey($Item.id)) {
        # Installed as a deployment stack: its last deployment is the record.
        $stk = Get-AbsStack $script:Stacks[$Item.id].Name
        if ($stk -and $stk.properties.PSObject.Properties['deploymentId'] -and $stk.properties.deploymentId) { $sd = Get-AbsArm "$($stk.properties.deploymentId)?api-version=2021-04-01"; if ($sd -and (-not $d -or [datetime]$sd.properties.timestamp -gt [datetime]$d.properties.timestamp)) { $d = $sd; $how = " (stack $($script:Stacks[$Item.id].Name))" } }
    }
    if (-not $d -and -not $script:Stacks.ContainsKey($Item.id) -and $Item.id -ne 'solution') {
        # A piece installed inside a deployment stack has no deployment record of its own; its resources are in the stack.
        $held = @(Get-AbsStackHeld $Item)
        if ($held.Count) { return [pscustomobject]@{ State = 'installed'; Detail = "$($held.Count) resource(s) in a deployment stack"; Deployment = $null } }
    }
    if (-not $d) { return [pscustomobject]@{ State = 'not installed'; Detail = 'no deployment record'; Deployment = $null } }
    $p = $d.properties
    if ($p.provisioningState -ne 'Succeeded') { return [pscustomobject]@{ State = 'failed'; Detail = "last deployment $($p.provisioningState) at $($p.timestamp)"; Deployment = $d } }
    $want = Get-AbsTemplateHash $Item
    $same = $want -and $p.PSObject.Properties['templateHash'] -and $p.templateHash -eq $want
    $state = if (-not $want) { 'installed' } elseif ($same) { 'installed' } else { 'update available' }
    $detail = "deployed $($p.timestamp)$how" + $(if ($state -eq 'update available') { ', a newer template is in the catalog' } elseif ($want) { ', same template as the catalog' } else { '' })
    if (Test-AbsDetectionItem $Item) { $x = Get-AbsDetectionSummary $Item; $detail += "; $($x.Text)"; if ($x.Missing) { $state = 'partly installed' } }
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
        # --param / --parameters-file values for the full template: solution.NAME applies to both stacks, intake.NAME or
        # content.NAME to one. Typed from the template, and a name the template does not have is refused, never dropped.
        $types = @{}; foreach ($prm in $Item.params) { $types[$prm.name] = $prm.type }
        foreach ($key in @('solution', $Item.id)) {
            if (-not ($s.pieceParameters -and $s.pieceParameters.Contains($key))) { continue }
            foreach ($k in @($s.pieceParameters[$key].Keys)) {
                if (-not $types.ContainsKey($k)) { throw [System.ArgumentException]::new("$key.$k is not a parameter of the full template. List them: abstract-sentinel list items, or the template's parameters.") }
                $v = $s.pieceParameters[$key][$k]
                if ($v -is [string]) { switch ($types[$k]) { 'bool' { $v = $v -eq 'true' } 'int' { $v = [int]$v } } }
                $P[$k] = $v
            }
        }
        # The two stacks stay what they are: the data stack never carries content, the content stack never the data plane,
        # and the playbooks stay their own item.
        if ($Item.id -eq 'intake') { $P.deployContent = $false }
        if ($Item.id -eq 'content') { $P.deployDataPlane = $false; $P.deployPlaybooks = $false }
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
            'fallbackTable' { $val = Get-AbsEffectiveFallback $s }
            'grantSentinelAutomationRole' { $val = [bool]$s.playbooks.grantSentinelAutomationRole }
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
    # Before the update check: installed as two stacks, 'solution' has no deployment record of its own.
    if ($Item.id -eq 'solution' -and (Get-AbsStackPlan $Item)) {
        # Everything, as two deployment stacks: the data stack (detach on removal) and then the content stack.
        foreach ($id in 'intake', 'content') { if (-not (Install-AbsTemplateItem -Item (Get-AbsItem -Id $id) -Action $Action)) { return $false } }
        return $true
    }
    if ($Action -eq 'update') {
        $st = Get-AbsTemplateStatus $Item
        if ($st.State -eq 'not installed') { Write-AbsCheck "$($Item.label) is not installed; nothing to update. Install it instead."; Add-AbsStep $Item.section $Item.id 'update' 'skipped' 'not installed'; return $true }
        Write-AbsInfo "Installed: $($st.Detail)"
    }
    $P = Get-AbsItemParameters $Item
    if (-not (Test-AbsRuleNameFree $Item $P)) { Add-AbsStep $Item.section $Item.id $Action 'failed' 'rule name taken or no endpoint'; return $false }
    if ($Item.id -in 'intake', 'solution' -or $Item.group -in 'vendor', 'family') {
        Show-AbsRouting -Settings $s -Measure:($Item.id -in 'intake', 'solution')
        $block = Test-AbsFallbackStores $s
        if ($block -and $Item.id -in 'intake', 'solution') { Add-AbsStep $Item.section $Item.id $Action 'failed' $block; return $false }
    }
    if (-not (Test-AbsPrerequisites -Item $Item)) { Add-AbsStep $Item.section $Item.id $Action 'failed' 'prerequisites'; return $false }
    $stack = Get-AbsStackPlan $Item
    $file = Get-AbsTemplateFile $Item
    Write-AbsHeading "$($Item.label)"
    Write-AbsInfo $Item.what
    Write-AbsInfo "Needs: $($Item.needs)"
    Write-AbsInfo "Template $($Item.template) (sha256 $($Item.sha256.Substring(0, 12))...), deployment $($Item.deployment), engine $(Get-AbsEngineLabel)"
    try { $changes = Invoke-AbsTemplatePreview -ResourceGroup $s.resourceGroup -Name $Item.deployment -TemplateFile $file -Parameters $P }
    catch { Write-AbsFail "Azure refused the preview: $($_.Exception.Message)"; Add-AbsStep $Item.section $Item.id $Action 'failed' "what-if: $($_.Exception.Message)"; return $false }
    Show-AbsWhatIf $changes
    $wereOn = @(if (Test-AbsDetectionItem $Item) { Show-AbsDetectionPlan $Item })
    if ($stack) { Show-AbsStackDiff -Stack $stack -Changes $changes }
    if ($script:S.WhatIf) { Add-AbsStep $Item.section $Item.id $Action 'preview' (($changes | Group-Object ChangeType | ForEach-Object { "$($_.Name) $($_.Count)" }) -join ', '); Write-AbsCheck 'Preview (--what-if): nothing changed.'; return $true }
    if (-not (Confirm-AbsChange "$Action $($Item.label) in $($s.resourceGroup)")) { Add-AbsStep $Item.section $Item.id $Action 'skipped' 'not confirmed'; return $false }
    Write-AbsInfo 'Deploying. A piece takes a few minutes; the full template up to about 25 on a new workspace.'
    $started = Get-Date
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $r = if ($stack) { Invoke-AbsTemplateDeploy -ResourceGroup $s.resourceGroup -Name $Item.deployment -TemplateFile $file -Parameters $P -Stack $stack.Name -Unmanage $stack.Unmanage }
        else { Invoke-AbsTemplateDeploy -ResourceGroup $s.resourceGroup -Name $Item.deployment -TemplateFile $file -Parameters $P }
        if ($r.State -eq 'Succeeded') { break }
        if ($attempt -eq 1 -and "$($r.Error)" -match 'InvalidOutputTable') {
            Write-AbsCheck 'Microsoft Sentinel has not created its tables yet on this new workspace. Waiting 3 minutes, then deploying again (a rerun changes nothing that already succeeded).'
            Start-Sleep -Seconds 180; continue
        }
        break
    }
    $secs = [int]((Get-Date) - $started).TotalSeconds
    # Also after a failed run: it may have replaced some of the detections before it stopped.
    $onAgain = if ($wereOn.Count) { Restore-AbsDetections $Item $wereOn } else { $true }
    if ($r.State -ne 'Succeeded') {
        Write-AbsFail "The deployment failed after $secs s: $($r.Error)"
        $hint = Get-AbsDeployFailureHint "$(Get-AbsRgPath)/providers/Microsoft.Resources/deployments/$($Item.deployment)"
        if ($hint) { Write-AbsCheck $hint }
        Write-AbsInfo "In the portal: $($s.resourceGroup), Deployments, $($Item.deployment). Fix what it names and run update."
        Add-AbsStep $Item.section $Item.id $Action 'failed' $r.Error
        return $false
    }
    Write-AbsOk "$($Item.label): deployment $($Item.deployment) succeeded in $secs s"
    foreach ($k in 'workspaceName', 'dataCollectionEndpointUrl', 'dataCollectionRuleImmutableId', 'logStreamName', 'dataCollectionRuleName', 'workbookId', 'abstractAppClientId') {
        if ($r.Outputs.ContainsKey($k) -and $r.Outputs[$k]) { Write-AbsOut ('    {0,-30} {1}' -f $k, $r.Outputs[$k]) }
    }
    $script:S.InMemory["outputs:$($Item.id)"] = $r.Outputs
    if (-not $onAgain) { Add-AbsStep $Item.section $Item.id $Action 'failed' 'deployed, but a detection that was on is now off'; return $false }
    if ($stack) {
        Add-AbsCreated 'deployment-stack' "$(Get-AbsRgPath)/providers/Microsoft.Resources/deploymentStacks/$($stack.Name)" $stack.Name
        if ($script:S.InMemory.ContainsKey("kept-pending:$($stack.Name)")) { Set-AbsKept $stack.Name $script:S.InMemory["kept-pending:$($stack.Name)"] }
        $script:S.InMemory.Remove('stack-cache') | Out-Null
    }
    else { Add-AbsCreated 'deployment' ($(Get-AbsDeploymentPath $Item) -replace '\?.*$', '') $Item.deployment }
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
function Get-AbsDeployFailureHint {
    # Plain words for a failed deployment whose reason only its operations carry. Sentinel refuses to re-create an analytics
    # rule (or other content) whose id was deleted a short while ago: a remove followed by a reinstall hits it (round 6,
    # evidence 579-581).
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$DeploymentId)
    $ops = Get-AbsArm "$DeploymentId/operations?api-version=2021-04-01"
    $msgs = @(@(Get-AbsList $ops) | Where-Object { $_.properties.provisioningState -eq 'Failed' } | ForEach-Object { [string]($_.properties.statusMessage | ConvertTo-Json -Depth 10 -Compress) })
    if ($msgs -match 'was recently deleted') {
        return 'Microsoft Sentinel still holds the id of a rule that was removed a short while ago and will not re-create it yet. Nothing is wrong with the setup: wait, then run the same command again (a rerun changes nothing that already succeeded).'
    }
    return ''
}
function Remove-AbsTemplateItem {
    [CmdletBinding()]
    param([object]$Item)
    Connect-AbsAzure | Out-Null
    if (Test-AbsDetectionItem $Item) { return (Remove-AbsDetections $Item) }
    $st = Get-AbsTemplateStatus $Item
    # Get-AbsOutputResource returns its list as one object; unroll it, or a deployment with two or more resources becomes a
    # single nested entry that a [string] parameter refuses (round 6, evidence 558).
    [string[]]$ids = @(if ($st.Deployment) { Get-AbsOutputResource $st.Deployment | ForEach-Object { $_ } })
    if (-not $ids.Count) { $ids = @(Get-AbsStackHeld $Item) }
    if ($st.State -eq 'not installed' -and -not $ids.Count) { Write-AbsOk "$($Item.label): no deployment record, nothing to remove."; Add-AbsStep $Item.section $Item.id 'remove' 'ok' 'not installed'; return $true }
    $own = Select-AbsOwned $Item $ids
    $present = @($own | Where-Object { Get-AbsArm "$_`?api-version=$(Get-AbsApiVersion (Get-AbsResourceType $_))" })
    $shared = @($ids | Where-Object { $_ -notin $own -and (Get-AbsResourceType $_) -ne 'Microsoft.Resources/deployments' })
    # An endpoint another rule still uses cannot be deleted (Azure: ExistingAssociationsPreventDelete), so it is kept, named
    # with the rules that hold it, until they go (round 6, evidence 573: intake remove before the vendor and family rules).
    $keptOwn = $false
    $dces = @($present | Where-Object { (Get-AbsResourceType $_) -eq 'Microsoft.Insights/dataCollectionEndpoints' })
    if ($dces.Count) {
        $rules = @((Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionRules?api-version=$(Get-AbsApiVersion 'Microsoft.Insights/dataCollectionRules')").value)
        foreach ($e in $dces) {
            $users = @($rules | Where-Object { $_.id -notin $present -and [string]$_.properties.dataCollectionEndpointId -eq $e } | ForEach-Object { ($_.id -split '/')[-1] })
            if ($users.Count) {
                $keptOwn = $true
                $present = @($present | Where-Object { $_ -ne $e })
                $shared += $e
                Write-AbsInfo "Keeping $(($e -split '/')[-1]): still used by $($users -join ', '). Remove those items, then remove this one again to delete it."
            }
        }
    }
    $lines = @($present | ForEach-Object { 'Delete  ' + ($_ -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', '') })
    if (-not $keptOwn) { $lines += "Delete  the deployment record $($Item.deployment) (the history entry, not a resource)" }
    else { $lines += "Keep    the deployment record $($Item.deployment): a later remove finds the kept endpoint through it" }
    if ($shared) { $lines += @($shared | ForEach-Object { 'Keep    ' + ($_ -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', '') + '  (shared, or data)' }) }
    # Abstract destinations the deployment itself created (its destinations output, action created) go with it, each by the id
    # it recorded and only while that configuration still has the recorded name; one it only updated was there before and
    # stays (round 6, evidence 578: the piece's remove left its destination in Abstract).
    $absDel = @()
    $o = if ($st.Deployment -and $st.Deployment.properties.PSObject.Properties['outputs']) { $st.Deployment.properties.outputs } else { $null }
    if ($o -and $o.PSObject.Properties['destinations']) {
        foreach ($d in @($o.destinations.value)) {
            if (-not $d.configurationId) { continue }
            if ($d.action -ne 'created') { $lines += "Keep    Abstract destination '$($d.name)' ($($d.configurationId)): this deployment updated it, it did not create it"; continue }
            $g = Invoke-AbsAbstract GET "/v2/configurations/$($d.configurationId)"
            if ($g.Status -eq 404) { $lines += "Gone    Abstract destination $($d.configurationId) (already deleted)"; continue }
            if ($g.Status -ne 200 -or $g.Json.name -ne $d.name) { $lines += "Keep    Abstract destination $($d.configurationId): it no longer reads back as '$($d.name)'"; continue }
            $absDel += $d; $lines += "Delete  Abstract destination '$($d.name)' ($($d.configurationId)), which this deployment created"
        }
    }
    Show-AbsPlan $lines "Preview: removing $($Item.label)"
    if ($present.Count) { Write-AbsCheck 'Any change made to these items in Azure (an edited query, tuning, a renamed workbook) is lost with them.' }
    if (-not (Confirm-AbsChange "delete $($present.Count) resource(s) of $($Item.label)")) { Add-AbsStep $Item.section $Item.id 'remove' 'skipped' 'not confirmed'; return $false }
    $failed = 0
    foreach ($id in $present) {
        $t = Get-AbsResourceType $id
        $r = Invoke-AbsRest -Method DELETE -Path "$id`?api-version=$(Get-AbsApiVersion $t)" -Wait
        if ($r.Status -ge 300 -and $r.Status -ne 404) { $failed++; Write-AbsFail "Could not delete $id ($($r.Status))"; Write-AbsLog $r.Text }
        else { Add-AbsRemoved $t $id }
    }
    foreach ($d in $absDel) {
        $x = Invoke-AbsAbstract DELETE "/v1/configurations/$($d.configurationId)?vendor_account_id=$([uri]::EscapeDataString($script:S.Settings.abstract.vendorAccountId))"
        if ($x.Status -lt 300 -or $x.Status -eq 404) { Add-AbsRemoved 'abstractDestination' $d.configurationId 'abstract' } else { $failed++; Write-AbsFail "Could not delete Abstract destination $($d.configurationId) ($($x.Status))" }
    }
    # What was deleted is no longer kept by either stack.
    foreach ($st in $script:Stacks.Values) {
        $k = @(Get-AbsKept $st.Name)
        if (@($k | Where-Object { $_ -in $present }).Count) { Set-AbsKept $st.Name @($k | Where-Object { $_ -notin $present }) }
    }
    $script:S.InMemory.Remove('stack-cache') | Out-Null
    if (-not $keptOwn) {
        $d = Invoke-AbsRest -Method DELETE -Path (Get-AbsDeploymentPath $Item) -Wait
        if ($d.Status -lt 300) { Add-AbsRemoved 'deployment' $Item.deployment }
    }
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

# ---------------------------------------------------------------------------------------------------------------------
# Deployment stacks. The two full-template items install as stacks unless --incremental (or install.mode incremental):
#   abstract-sentinel-data     Data collection (workspace tables, endpoint, rules): detachAll, so removing the stack or an
#                              item from it never deletes a table or its data.
#   abstract-sentinel-content-stack  Content (rules, workbooks, playbooks, automation rules): detachAll too. A re-run never undoes
#                              what the customer changed: a part turned off stays in Azure, with its edits and tuning, and
#                              is listed as kept. Removal is explicit only (Remove items, or remove --items), after a
#                              preview of what goes and a warning that edits to it are lost.
# Pieces stay plain incremental deployments. Uninstall deletes the content stack's resources after the same preview; tables
# go only by a separate, typed step.
# ---------------------------------------------------------------------------------------------------------------------
$script:Stacks = @{ intake = @{ Name = 'abstract-sentinel-data'; Unmanage = 'detachAll' }; content = @{ Name = 'abstract-sentinel-content-stack'; Unmanage = 'detachAll' } }
function Get-AbsStackPlan {
    [CmdletBinding()]
    param([object]$Item)
    if ($script:S.Settings.install.mode -eq 'incremental') { return $null }
    if ($Item.id -eq 'solution') { return [pscustomobject]@{ Name = 'two stacks'; Unmanage = '' } }
    if ($script:Stacks.ContainsKey($Item.id)) { return [pscustomobject]$script:Stacks[$Item.id] }
    return $null
}
function Get-AbsStack([string]$Name) { Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Resources/deploymentStacks/$Name`?api-version=2024-03-01" }
function Show-AbsStackDiff {
    # What the stack holds today and the template no longer has is let go (detachAll), never deleted. Those, and every item
    # let go on an earlier run that still exists, are listed on every run: kept, with the customer's edits; Remove deletes them.
    [CmdletBinding()]
    param([object]$Stack, [object[]]$Changes)
    $cur = Get-AbsStack $Stack.Name
    $keep = @($Changes | ForEach-Object { ([string]$_.ResourceId).ToLowerInvariant() })
    $held = if ($cur -and $cur.properties.PSObject.Properties['resources']) { @($cur.properties.resources | ForEach-Object id) } else { @() }
    $gone = @($held | Where-Object { $_ -and ($_.ToLowerInvariant() -notin $keep) })
    $s = $script:S.Settings
    $last = if ($cur -and $cur.properties.PSObject.Properties['detachedResources']) { @($cur.properties.detachedResources | ForEach-Object id) } else { @() }
    $before = @(@(Get-AbsKept $Stack.Name) + $last | Where-Object { $_ -and ($_.ToLowerInvariant() -notin $keep) })
    $kept = @(@($before + $gone) | Select-Object -Unique | Where-Object { Get-AbsArm "$_`?api-version=$(Get-AbsApiVersion (Get-AbsResourceType $_))" })
    # Saved to install.keptByStack only once the deployment succeeds (Install-AbsTemplateItem), never on a preview.
    $script:S.InMemory["kept-pending:$($Stack.Name)"] = @($kept)
    if (-not $cur) { Write-AbsInfo "Stack $($Stack.Name) is new." }
    if (-not $kept.Count) { Write-AbsOk "Stack $($Stack.Name): nothing deployed is left unselected."; return }
    Show-AbsPlan @($kept | ForEach-Object { 'Kept   ' + ($_ -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', '') }) "Deployed but no longer selected: $($kept.Count) item(s) kept; use Remove to delete them"
    $script:S.InMemory["stack-diff:$($Stack.Name)"] = $kept
}
function Remove-AbsStacks {
    # Uninstall: the content stack and what it holds. The data stack is left whole, record and resources: removing its record
    # (round 6, evidence 558) left the endpoint and rules with no record that intake remove could delete them through.
    [CmdletBinding(SupportsShouldProcess)]
    param([switch]$Tables)
    Connect-AbsAzure | Out-Null
    $content = Get-AbsStack 'abstract-sentinel-content-stack'; $data = Get-AbsStack 'abstract-sentinel-data'
    $keepData = 'Keep    stack abstract-sentinel-data and everything it holds (workspace tables, endpoint, rules); intake remove deletes the endpoint and rules'
    if (-not $content) {
        if ($data) { Write-AbsInfo 'No content stack in this resource group: nothing to uninstall.'; Write-AbsInfo $keepData.Substring(8) }
        else { Write-AbsOk 'No Abstract deployment stack in this resource group.' }
        Add-AbsStep 'intake' 'stacks' 'remove' 'ok' 'no content stack'
        if ($Tables) { [void](Remove-AbsTables) }
        return $true
    }
    $lines = @()
    if ($content.properties.PSObject.Properties['resources']) { $lines += @(@($content.properties.resources) | ForEach-Object { 'Delete  ' + ($_.id -replace '^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/', '') }) }
    if ($data) { $lines += $keepData }
    Show-AbsPlan $lines 'Preview: uninstall (content stack)'
    Write-AbsCheck 'Any change made to these items in Azure (an edited query, tuning, a renamed workbook) is lost with them.'
    if (-not (Confirm-AbsChange 'delete the content stack and its resources')) { return $false }
    if (-not $PSCmdlet.ShouldProcess('abstract-sentinel-content-stack', 'delete stack')) { return $false }
    $path = "$(Get-AbsRgPath)/providers/Microsoft.Resources/deploymentStacks/abstract-sentinel-content-stack?api-version=2024-03-01&unmanageAction.Resources=delete"
    $r = Invoke-AbsBusy 'Removing stack abstract-sentinel-content-stack' { Invoke-AbsRest -Method DELETE -Path $path -Wait }
    $ok = ($r.Status -lt 300 -or $r.Status -eq 404)
    if ($ok) { Add-AbsRemoved 'deployment-stack' 'abstract-sentinel-content-stack'; Write-AbsOk 'Stack abstract-sentinel-content-stack removed (deleteResources)' } else { Write-AbsFail "Stack abstract-sentinel-content-stack: $($r.Status) $($r.Text)" }
    $script:S.InMemory.Remove('stack-cache') | Out-Null
    Add-AbsStep 'intake' 'stacks' 'remove' $(if ($ok) { 'changed' } else { 'failed' }) 'content stack deleted, data stack kept'
    if ($Tables) { [void](Remove-AbsTables) }
    return $ok
}
function Remove-AbsTables {
    # Tables are never removed with a stack. Each one is dropped only when its name is typed back: a vendor table such as
    # OktaV2_CL may also be written by Microsoft's own connector.
    [CmdletBinding(SupportsShouldProcess)]
    param()
    $w = Get-AbsWorkspace
    if (-not $w) { Write-AbsInfo 'No workspace.'; return $true }
    # The API connector's four tables (round 7 piece 952b9293) are offered too; each still goes only when typed.
    $names = @('AbstractEventLogs_CL', 'AbstractInsights_CL', 'AbstractRules_CL', 'AbstractVolume_CL', 'AbstractMttx_CL') + @(@($script:S.Settings.intake.vendors) | ForEach-Object { $v = $_; @(($script:S.Manifest.form.vendors | Where-Object option -EQ $v).tables) } | Where-Object { $_ -like '*_CL' }) + @(if ($script:S.Settings.intake.lakeTable) { $script:S.Settings.intake.lakeTable })
    foreach ($n in ($names | Select-Object -Unique)) {
        $tbl = Get-AbsArm "$($w.id)/tables/$n`?api-version=2022-10-01"
        if (-not $tbl) { continue }
        Write-AbsCheck "Table ${n}: dropping it deletes every row in it, including rows another connector wrote."
        if ($script:S.NonInteractive) { Write-AbsInfo "Kept $n (a table is dropped when its name is typed in the menu)."; continue }
        if ((Read-AbsValue "Type $n to drop it, or press Enter to keep it" '') -ne $n) { Write-AbsInfo "Kept $n."; continue }
        if (-not $PSCmdlet.ShouldProcess($n, 'drop table')) { continue }
        $r = Invoke-AbsRest -Method DELETE -Path "$($w.id)/tables/$n`?api-version=2022-10-01" -Wait
        if ($r.Status -lt 300) { Add-AbsRemoved 'table' "$($w.id)/tables/$n"; Write-AbsOk "Dropped $n" } else { Write-AbsFail "$n`: $($r.Status) $($r.Text)" }
    }
    return $true
}

# ---------------------------------------------------------------------------------------------------------------------
# Checks before a deploy: the resource providers, the right to create role assignments, and a Key Vault name held by a
# soft-deleted vault.
# ---------------------------------------------------------------------------------------------------------------------
function Test-AbsPrerequisites {
    [CmdletBinding()]
    [OutputType([bool])]
    param([object]$Item)
    $sub = $script:S.Account.SubscriptionId
    $ok = $true
    foreach ($ns in 'Microsoft.SecurityInsights', 'Microsoft.OperationalInsights', 'Microsoft.Insights') {
        $p = Get-AbsArm "/subscriptions/$sub/providers/$ns`?api-version=2021-04-01"
        if (-not $p) { Write-AbsTrace 'verbose' "provider $ns could not be read; Azure says at deploy time if it is missing"; continue }
        $state = [string]$p.registrationState
        if ($state -eq 'Registered') { Write-AbsTrace 'verbose' "provider $ns registered"; continue }
        Write-AbsCheck "Resource provider $ns is $state on the subscription."
        if ($script:S.WhatIf) { Write-AbsCheck "Preview (--what-if): $ns would be registered before the deploy."; continue }
        if (Confirm-AbsChange "register resource provider $ns") {
            $r = Invoke-AbsRest -Method POST -Path "/subscriptions/$sub/providers/$ns/register?api-version=2021-04-01"
            if ($r.Status -lt 300) { Write-AbsOk "Registering $ns (takes a minute or two)"; Add-AbsStep 'setup' $ns 'install' 'changed' 'provider registration' }
            else { Write-AbsFail "You cannot register ${ns} ($($r.Status)). Ask a subscription Owner or Contributor to run: az provider register --namespace $ns"; $ok = $false }
        } else { $ok = $false }
    }
    if ($Item.id -in 'intake', 'solution', 'playbooks' -or $Item.group -in 'vendor', 'family', 'playbook', 'discovery') {
        $scope = Get-AbsRgPath
        $perm = Get-AbsArm "$scope/providers/Microsoft.Authorization/permissions?api-version=2022-04-01"
        $can = $false
        foreach ($x in @(Get-AbsList $perm)) {
            $acts = @($x.actions); $not = @($x.notActions)
            if (($acts -contains '*' -or $acts -contains 'Microsoft.Authorization/*' -or $acts -contains 'Microsoft.Authorization/roleAssignments/write' -or $acts -contains 'Microsoft.Authorization/roleAssignments/*') -and
                -not ($not -contains 'Microsoft.Authorization/*/Write' -or $not -contains 'Microsoft.Authorization/roleAssignments/write')) { $can = $true }
        }
        if ($perm -and -not $can) { Write-AbsCheck "You cannot create role assignments on $($script:S.Settings.resourceGroup): the template grants the Abstract app Monitoring Metrics Publisher on the rule, which needs User Access Administrator or Owner. Ask for it, or install without the app's Object ID and grant it later." }
        elseif ($can) { Write-AbsTrace 'verbose' 'can create role assignments' }
    }
    if ($Item.id -in 'keyvault', 'solution', 'playbooks' -and $script:S.Settings.keyVault.name) {
        if (-not (Test-AbsDeletedVault)) { $ok = $false }
    }
    return $ok
}
function Test-AbsDeletedVault {
    # A vault name held by a soft-deleted vault cannot be reused until it is purged (7 to 90 days): recover it, or pick another name.
    [CmdletBinding()]
    [OutputType([bool])]
    param()
    $s = $script:S.Settings
    $name = $s.keyVault.name
    $live = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.KeyVault/vaults/$name`?api-version=2023-07-01"
    if ($live) { return $true }
    $del = Get-AbsArm "/subscriptions/$($script:S.Account.SubscriptionId)/providers/Microsoft.KeyVault/deletedVaults?api-version=2023-07-01"
    $hit = @(Get-AbsList $del) | Where-Object { $_.name -eq $name } | Select-Object -First 1
    if (-not $hit) { return $true }
    Write-AbsCheck "Key Vault $name was deleted on $($hit.properties.deletionDate) and is held until $($hit.properties.scheduledPurgeDate): its name cannot be reused before then."
    $pick = Select-AbsOne 'What to do' @([pscustomobject]@{ value = 'recover'; label = "Recover $name (its role assignments are not restored; this tool grants them again)" },
        [pscustomobject]@{ value = 'rename'; label = 'Use a new name' }, [pscustomobject]@{ value = 'stop'; label = 'Stop here' }) 1 -BackValue 'stop'
    switch ($pick) {
        'recover' {
            if (-not (Confirm-AbsChange "recover Key Vault $name")) { return $false }
            $body = @{ location = $hit.properties.location; properties = @{ createMode = 'recover'; tenantId = $script:S.Account.TenantId; sku = @{ family = 'A'; name = 'standard' } } }
            $r = Invoke-AbsRest -Method PUT -Path "$(Get-AbsRgPath)/providers/Microsoft.KeyVault/vaults/$name`?api-version=2023-07-01" -Body $body -Wait
            if ($r.Status -lt 300) { Write-AbsOk "Recovered $name"; Add-AbsStep 'playbooks' 'keyvault' 'install' 'changed' 'recovered'; return $true }
            Write-AbsFail "Azure refused the recovery ($($r.Status)): $($r.Text)"; return $false
        }
        'rename' { $s.keyVault.name = Read-AbsValue 'New Key Vault name' ("abskv-" + ([guid]::NewGuid().ToString('n').Substring(0, 8))) '^[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]$' 'Use 3 to 24 letters, digits and hyphens.'; return $true }
        default { return $false }
    }
}

function Get-AbsStackHeld {
    # An item installed through a stack has no deployment record of its own: its resources are the ones either stack holds,
    # or let go on an earlier run (install.keptByStack), found by name in the item's template, or by type and display name
    # for a resource named by a GUID. The content stack is named abstract-sentinel-content-stack: its deployment must not share a name with the template's nested content module.
    [CmdletBinding()]
    [OutputType([string[]])]
    param([object]$Item)
    if (-not $Item.PSObject.Properties['template'] -or -not $Item.template) { return @() }
    $held = @()
    foreach ($st in $script:Stacks.Values) {
        $stk = Get-AbsStackCached $st.Name
        if ($stk) { foreach ($k in 'resources', 'detachedResources') { if ($stk.properties.PSObject.Properties[$k]) { $held += @($stk.properties.$k | ForEach-Object id) } } }
        $held += @(Get-AbsKept $st.Name)
    }
    $held = @($held | Where-Object { $_ } | Select-Object -Unique)
    if (-not $held.Count) { return @() }
    $text = Get-Content -LiteralPath (Get-AbsTemplateFile $Item) -Raw
    # Only a resource of a type the item's template declares is the item's: a template that merely names another resource
    # (the Abstract destination names the rule it sends to) does not hold it.
    $declared = @(Get-AbsDeclaredTypes ($text | ConvertFrom-Json -Depth 100) | ForEach-Object { ($_ -split '/')[-1].ToLowerInvariant() } | Select-Object -Unique)
    $out = @()
    foreach ($id in $held) {
        $leaf = ($id -split '/')[-1]
        if (((Get-AbsResourceType $id) -split '/')[-1].ToLowerInvariant() -notin $declared) { continue }
        if ($text.Contains($leaf)) { $out += $id; continue }
        # A resource named by a guid (an analytics rule, a workbook, an automation rule): the name is computed in the
        # template, so the resource is matched by its type and display name instead.
        $type = Get-AbsResourceType $id
        if ($leaf -notmatch '^[0-9a-fA-F-]{36}$' -or -not $text.Contains(($type -split '/')[-1])) { continue }
        $r = Get-AbsArmCached "$id`?api-version=$(Get-AbsApiVersion $type)"
        $dn = if ($r -and $r.PSObject.Properties['properties'] -and $r.properties -and $r.properties.PSObject.Properties['displayName']) { [string]$r.properties.displayName } else { '' }
        if ($dn -and $text.Contains($dn)) { $out += $id }
    }
    return @($out)
}
function Get-AbsDeclaredTypes([object]$Template) {
    # Every resource type a template declares, nested deployments included (resources as an array or, in language
    # version 2.0, an object of symbolic names).
    if ($null -eq $Template -or -not $Template.PSObject.Properties['resources']) { return }
    $res = $Template.resources
    $list = if ($res -is [System.Collections.IEnumerable] -and $res -isnot [string]) { @($res) } else { @($res.PSObject.Properties | ForEach-Object Value) }
    foreach ($r in $list) {
        if ($r.PSObject.Properties['type']) { [string]$r.type }
        if ($r.PSObject.Properties['properties'] -and $r.properties -and $r.properties.PSObject.Properties['template']) { Get-AbsDeclaredTypes $r.properties.template }
    }
}
function Get-AbsStackCached([string]$Name) {
    # One read of each stack per run of status checks; cleared after a stack deployment or removal.
    if (-not $script:S.InMemory.ContainsKey('stack-cache')) { $script:S.InMemory['stack-cache'] = @{} }
    $c = $script:S.InMemory['stack-cache']
    if (-not $c.ContainsKey("stack:$Name")) { $c["stack:$Name"] = Get-AbsStack $Name }
    return $c["stack:$Name"]
}
function Get-AbsArmCached([string]$Path) {
    if (-not $script:S.InMemory.ContainsKey('stack-cache')) { $script:S.InMemory['stack-cache'] = @{} }
    $c = $script:S.InMemory['stack-cache']
    if (-not $c.ContainsKey($Path)) { $c[$Path] = Get-AbsArm $Path }
    return $c[$Path]
}
$script:DataStackTypes = @('Microsoft.Insights/dataCollectionRules', 'Microsoft.Insights/dataCollectionEndpoints', 'Microsoft.OperationalInsights/workspaces/tables', 'Microsoft.OperationalInsights/workspaces')
function Get-AbsKept([string]$Stack) {
    # What a stack let go on an earlier run, per stack (install.keptByStack). A file from before the split has one list
    # (install.kept); its entries are given to the data or the content stack by resource type.
    $i = $script:S.Settings.install
    $out = @()
    if ($i.Contains('keptByStack') -and $i.keptByStack -is [System.Collections.IDictionary] -and $i.keptByStack.Contains($Stack)) { $out += @($i.keptByStack[$Stack]) }
    if ($i.Contains('kept')) {
        $dataStack = $script:Stacks['intake'].Name
        foreach ($id in @($i.kept)) { if ($id -and (((Get-AbsResourceType $id) -in $script:DataStackTypes) -eq ($Stack -eq $dataStack))) { $out += $id } }
    }
    return @($out | Where-Object { $_ } | Select-Object -Unique)
}
function Set-AbsKept([string]$Stack, [object[]]$Ids) {
    $i = $script:S.Settings.install
    if (-not ($i.Contains('keptByStack') -and $i.keptByStack -is [System.Collections.IDictionary])) { $i['keptByStack'] = [ordered]@{} }
    $i.keptByStack[$Stack] = @($Ids | Where-Object { $_ })
    if ($i.Contains('kept')) {
        # the legacy list keeps only what belongs to the other stack until that stack runs too
        $dataStack = $script:Stacks['intake'].Name
        $i.kept = @(@($i.kept) | Where-Object { $_ -and (((Get-AbsResourceType $_) -in $script:DataStackTypes) -ne ($Stack -eq $dataStack)) })
    }
}
