
# =====================================================================================================================
# 7. Playbooks: the automation rules that run them, and a test run of one playbook on a test incident.
# =====================================================================================================================
$script:SecurityInsightsApp = '98785600-1bb7-4fb9-b9fa-19afe2c8a360'      # Azure Security Insights, the same in every tenant
$script:AutomationContributor = 'f4c81013-99ee-4d62-a7ee-b3f1f648599a'    # Microsoft Sentinel Automation Contributor
$script:SI = '2024-09-01'

function Resolve-AbsTokenText([string]$Text) {
    $Text.Replace('{{workspaceId}}', (Get-AbsWorkspacePath)).Replace('{{resourceGroupId}}', (Get-AbsRgPath)).Replace('{{tenantId}}', $script:S.Account.TenantId)
}
function Test-AbsAutomationGrant {
    # Can Microsoft Sentinel run playbooks in this resource group? Read only.
    [CmdletBinding()]
    [OutputType([bool])]
    param()
    $sp = Invoke-AbsRest -Method GET -Path "/v1.0/servicePrincipals(appId='$script:SecurityInsightsApp')?`$select=id" -Resource graph
    if ($sp.Status -ne 200) { return $false }
    $ra = Invoke-AbsRest -Method GET -Path "$(Get-AbsRgPath)/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&`$filter=principalId%20eq%20'$($sp.Json.id)'"
    return [bool](@(Get-AbsList $ra.Json) | Where-Object { $_.properties.roleDefinitionId -like "*/$script:AutomationContributor" })
}
function Get-AbsAutomationStatus {
    $found = @()
    foreach ($a in $script:S.Manifest.automationRules) {
        $r = Get-AbsArm "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/automationRules/$($a.id)?api-version=$script:SI"
        if ($r) { $found += "$($r.properties.displayName) ($(if ($r.properties.triggeringLogic.isEnabled) { 'on' } else { 'off' }))" }
    }
    $n = @($script:S.Manifest.automationRules).Count
    $state = if ($found.Count -eq $n) { 'installed' } elseif ($found.Count) { 'partly installed' } else { 'not installed' }
    return [pscustomobject]@{ State = $state; Detail = "$($found.Count) of $n$(if ($found) { ': ' + ($found -join '; ') })" }
}
function Install-AbsAutomation {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    if (-not (Test-AbsAutomationGrant)) {
        Write-AbsFail 'Azure Security Insights has no Microsoft Sentinel Automation Contributor role on this resource group, so automation rules cannot run playbooks here.'
        Write-AbsInfo "Ask an Owner to grant it: az role assignment create --assignee $script:SecurityInsightsApp --role 'Microsoft Sentinel Automation Contributor' --scope $(Get-AbsRgPath), then wait about 10 minutes. Or grant it here, as an opt-in: abstract-sentinel playbooks install --items automation-grant --grant-automation-role (menu 7, Grant Sentinel permission to run playbooks)."
        Add-AbsStep 'playbooks' 'automation-rules' 'install' 'failed' 'missing Microsoft Sentinel Automation Contributor for Azure Security Insights'
        return $false
    }
    $missing = @()
    foreach ($a in $script:S.Manifest.automationRules) {
        $wf = ((Resolve-AbsTokenText ($a.properties | ConvertTo-Json -Depth 30)) | ConvertFrom-Json -Depth 30).actions[0].actionConfiguration.logicAppResourceId
        if (-not (Get-AbsArm "$wf`?api-version=2019-05-01")) { $missing += ($wf -split '/')[-1] }
    }
    if ($missing) { Write-AbsFail "Install these playbooks before the automation rules: $($missing -join ', ')"; Add-AbsStep 'playbooks' 'automation-rules' 'install' 'failed' "missing $($missing -join ', ')"; return $false }
    Show-AbsPlan @($script:S.Manifest.automationRules | ForEach-Object { "Create or update  automation rule $($_.properties.displayName) (installed off)" })
    if (-not (Confirm-AbsChange 'install the playbook automation rules')) { Add-AbsStep 'playbooks' 'automation-rules' 'install' 'skipped'; return $false }
    $ok = $true
    foreach ($a in $script:S.Manifest.automationRules) {
        $props = (Resolve-AbsTokenText ($a.properties | ConvertTo-Json -Depth 30)) | ConvertFrom-Json -Depth 30
        $path = "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/automationRules/$($a.id)?api-version=$script:SI"
        $r = Invoke-AbsRest -Method PUT -Path $path -Body @{ properties = $props }
        if ($r.Status -ge 300) { $ok = $false; Write-AbsFail "$($props.displayName): $($r.Text)" } else { Add-AbsCreated 'automationRule' ($path -replace '\?.*$', '') $props.displayName; Write-AbsOk "$($props.displayName) (off)" }
    }
    Add-AbsStep 'playbooks' 'automation-rules' 'install' $(if ($ok) { 'changed' } else { 'failed' }) "$(@($script:S.Manifest.automationRules).Count) rules"
    return $ok
}
function Remove-AbsAutomation {
    [CmdletBinding()]
    param()
    $here = @($script:S.Manifest.automationRules | Where-Object { Get-AbsArm "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/automationRules/$($_.id)?api-version=$script:SI" })
    if (-not $here) { Write-AbsOk 'No playbook automation rule to remove.'; return $true }
    Show-AbsPlan @($here | ForEach-Object { "Delete  automation rule $($_.properties.displayName)" })
    if (-not (Confirm-AbsChange "delete $($here.Count) automation rule(s)")) { return $false }
    foreach ($a in $here) {
        $p = "$(Get-AbsWorkspacePath)/providers/Microsoft.SecurityInsights/automationRules/$($a.id)"
        $r = Invoke-AbsRest -Method DELETE -Path "$p`?api-version=$script:SI"
        if ($r.Status -lt 300) { Add-AbsRemoved 'automationRule' $p }
    }
    Add-AbsStep 'playbooks' 'automation-rules' 'remove' 'changed' "$($here.Count) rules"
    return $true
}

function Invoke-AbsPlaybookTest {
    # A test analytics rule raises one incident; the chosen playbook runs on it through Sentinel's runPlaybook; the run
    # history is shown (action names and statuses, never inputs or outputs); then the incident is closed and the rule removed.
    [CmdletBinding()]
    param([string]$Playbook = '', [int]$WaitMinutes = 20)
    Connect-AbsAzure | Out-Null
    $names = @('Abstract-Enrich-Incident', 'Abstract-Verdict', 'Abstract-Tune-At-Source')
    if (-not $Playbook) { $Playbook = Select-AbsOne 'Playbook to test' @($names | ForEach-Object { [pscustomobject]@{ value = $_; label = $_ } }) 1 }
    $wf = "$(Get-AbsRgPath)/providers/Microsoft.Logic/workflows/$Playbook"
    if (-not (Get-AbsArm "$wf`?api-version=2019-05-01")) { Write-AbsFail "Playbook $Playbook is not installed in $($script:S.Settings.resourceGroup)."; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'playbook not installed'; return $false }
    if (-not (Test-AbsAutomationGrant)) {
        Write-AbsFail 'Microsoft Sentinel cannot run playbooks in this resource group: Azure Security Insights has no Microsoft Sentinel Automation Contributor role on it.'
        Write-AbsInfo "Ask an Owner to grant it: az role assignment create --assignee $script:SecurityInsightsApp --role 'Microsoft Sentinel Automation Contributor' --scope $(Get-AbsRgPath), then wait about 10 minutes. Or grant it here, as an opt-in: abstract-sentinel playbooks install --items automation-grant --grant-automation-role (menu 7, Grant Sentinel permission to run playbooks)."
        Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'missing Microsoft Sentinel Automation Contributor for Azure Security Insights'
        return $false
    }
    $ws = Get-AbsWorkspacePath
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss')
    $rid = [guid]::NewGuid().ToString()
    $title = "abstract-sentinel test $stamp"
    Show-AbsPlan @("Create  analytics rule '$title' (every 5 minutes, a print query, no data needed) that raises one incident",
        "Run     $Playbook on that incident (Sentinel runPlaybook)", "Close   the incident (Undetermined), then delete the test rule")
    if (-not (Confirm-AbsChange "test $Playbook on a test incident")) { Add-AbsStep 'playbooks' 'playbook-test' 'run' 'skipped'; return $false }
    # --insight and --src-ip put a real Abstract insight id and address on the test incident (Verdict reads the insight;
    # Tune at Source tunes the address); without them the values are placeholders the playbooks answer as not found.
    $iid = if ($script:S.InMemory['flag:insight'] -match '^[A-Za-z0-9_-]{1,64}$') { $script:S.InMemory['flag:insight'] } else { "abstract-sentinel-test-$stamp" }
    $sip = if ($script:S.InMemory['flag:src-ip'] -match '^[0-9a-fA-F:\.]{3,45}$') { $script:S.InMemory['flag:src-ip'] } else { '203.0.113.10' }
    $q = "print AbstractInsightId = '$iid', SrcIpAddr = '$sip', EventProduct = 'abstract-sentinel test', Title = '$title'"
    $body = @{ kind = 'Scheduled'; properties = @{ displayName = $title; enabled = $true; query = $q; queryFrequency = 'PT5M'; queryPeriod = 'PT5M'; severity = 'Informational'
            triggerOperator = 'GreaterThan'; triggerThreshold = 0; suppressionDuration = 'PT1H'; suppressionEnabled = $false; tactics = @()
            customDetails = @{ AbstractInsightId = 'AbstractInsightId'; SrcIpAddr = 'SrcIpAddr'; EventProduct = 'EventProduct' }
            entityMappings = @(@{ entityType = 'IP'; fieldMappings = @(@{ identifier = 'Address'; columnName = 'SrcIpAddr' }) })
            incidentConfiguration = @{ createIncident = $true; groupingConfiguration = @{ enabled = $false; reopenClosedIncident = $false; lookbackDuration = 'PT5H'; matchingMethod = 'AllEntities'; groupByEntities = @(); groupByAlertDetails = @(); groupByCustomDetails = @() } } } }
    $rulePath = "$ws/providers/Microsoft.SecurityInsights/alertRules/$rid"
    $r = Invoke-AbsRest -Method PUT -Path "$rulePath`?api-version=$script:SI" -Body $body
    if ($r.Status -ge 300) { Write-AbsFail "Sentinel refused the test rule: $($r.Text)"; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'test rule refused'; return $false }
    Add-AbsCreated 'alertRule' $rulePath $title
    $result = $false
    $inc = $null
    try {
        Write-AbsInfo "Waiting for the incident (the rule runs every 5 minutes; up to $WaitMinutes minutes)."
        $inc = $null; $deadline = (Get-Date).AddMinutes($WaitMinutes)
        while (-not $inc -and (Get-Date) -lt $deadline) {
            Start-Sleep -Seconds 30
            $l = Get-AbsArm "$ws/providers/Microsoft.SecurityInsights/incidents?api-version=$script:SI&`$orderby=properties/createdTimeUtc%20desc&`$top=20"
            $inc = @(Get-AbsList $l) | Where-Object { $_.properties.title -like "*$title*" } | Select-Object -First 1
        }
        if (-not $inc) { Write-AbsFail 'No incident in time.'; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'no incident'; return $false }
        Write-AbsOk "Incident $($inc.properties.incidentNumber): $($inc.properties.title)"
        # The playbooks read the insight id and the address from the incident's alert; an incident can be listed a moment
        # before its alert is attached (run 523: the first Verdict run found no insight id), so wait for the alert.
        $alertDeadline = (Get-Date).AddMinutes(3)
        do {
            $al = Invoke-AbsRest -Method POST -Path "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)/alerts?api-version=$script:SI"
            $alerts = @(Get-AbsList $al.Json)
            if (-not $alerts.Count) { Start-Sleep -Seconds 15 }
        } while (-not $alerts.Count -and (Get-Date) -lt $alertDeadline)
        Write-AbsLog "test incident alerts: $($alerts.Count)"
        if ($Playbook -eq 'Abstract-Tune-At-Source') {
            # Tune at Source acts on an incident closed as a false positive (its automation rule runs on closed incidents),
            # so the test closes it that way first.
            $ip = Get-AbsArm "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)?api-version=$script:SI"
            $cb = @{ etag = $ip.etag; properties = @{ title = $ip.properties.title; severity = $ip.properties.severity; status = 'Closed'; classification = 'FalsePositive'; classificationReason = 'IncorrectAlertLogic'; classificationComment = 'abstract-sentinel playbook test: closed as a false positive for Tune at Source' } }
            $c = Invoke-AbsRest -Method PUT -Path "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)?api-version=$script:SI" -Body $cb
            if ($c.Status -lt 300) { Write-AbsOk "Closed incident $($inc.properties.incidentNumber) as a false positive (what Tune at Source acts on)"; $script:S.InMemory['test-closed'] = $true }
        }
        # runPlaybook can hand the playbook the incident before Sentinel attaches its alert to the payload (measured on
        # 2026-12-05: 2 of 3 runs had alerts = [] in the trigger body while the incident API listed 1 alert), and the
        # playbook then reads no insight id or address. The test reads its own run's trigger body and runs it again, up to
        # three times, until the payload carries the alert.
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            $before = Get-AbsArm "$wf/runs?api-version=2019-05-01&`$top=5"
            $prev = @(@(Get-AbsList $before) | ForEach-Object name)
            $run = Invoke-AbsRest -Method POST -Path "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)/runPlaybook?api-version=2024-04-01-preview" -Body @{ logicAppsResourceId = $wf; tenantId = $script:S.Account.TenantId }
            if ($run.Status -ge 300) { Write-AbsFail "runPlaybook refused ($($run.Status)): $($run.Text)"; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' "runPlaybook $($run.Status)"; return $false }
            $done = $null; $deadline = (Get-Date).AddMinutes(10)
            while (-not $done -and (Get-Date) -lt $deadline) {
                Start-Sleep -Seconds 15
                $l = Get-AbsArm "$wf/runs?api-version=2019-05-01&`$top=5"
                $new = @(@(Get-AbsList $l) | Where-Object { $_.name -notin $prev })
                if ($new -and $new[0].properties.status -notin 'Running', 'Waiting') { $done = $new[0] }
            }
            if (-not $done) { Write-AbsFail 'The run did not finish in time.'; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'run timeout'; return $false }
            $trig = Get-AbsArm "$wf/runs/$($done.name)?api-version=2019-05-01"
            $tl = if ($trig -and $trig.properties.PSObject.Properties['trigger'] -and $trig.properties.trigger.PSObject.Properties['outputsLink']) { [string]$trig.properties.trigger.outputsLink.uri } else { '' }
            $n = -1
            if ($tl) { try { $tb = Invoke-RestMethod -Uri $tl -TimeoutSec 60; $n = @($tb.body.object.properties.alerts).Count } catch { Write-AbsLog "trigger body not read: $($_.Exception.Message)" } }
            Write-AbsLog "playbook test run $($done.name): alerts in the trigger body $n"
            if ($n -ne 0 -or $attempt -eq 3) { break }
            Write-AbsInfo "Run $($done.name) got the incident without its alert (a Sentinel timing); running the playbook again in 60 s."
            Start-Sleep -Seconds 60
        }
        Write-AbsHeading "Run history: $Playbook run $($done.name)"
        Write-AbsOut ("  status {0}, started {1}, ended {2}" -f $done.properties.status, $done.properties.startTime, $done.properties.endTime)
        $acts = Get-AbsArm "$wf/runs/$($done.name)/actions?api-version=2019-05-01"
        foreach ($x in (@(Get-AbsList $acts) | Sort-Object name)) { Write-AbsOut ('    {0,-50} {1}' -f $x.name, $x.properties.status) }
        $comments = Get-AbsArm "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)/comments?api-version=$script:SI"
        Write-AbsOut "  incident comments after the run: $(@(Get-AbsList $comments).Count)"
        $result = $done.properties.status -eq 'Succeeded'
        Add-AbsStep 'playbooks' 'playbook-test' 'run' $(if ($result) { 'ok' } else { 'warning' }) ("{0} run {1}: {2}; {3} actions; incident {4}" -f $Playbook, $done.name, $done.properties.status, @(Get-AbsList $acts).Count, $inc.properties.incidentNumber)
        $script:S.InMemory['playbook-test'] = [pscustomobject]@{ playbook = $Playbook; run = $done.name; status = $done.properties.status; incident = $inc.properties.incidentNumber
            actions = @(@(Get-AbsList $acts) | Sort-Object name | ForEach-Object { [pscustomobject]@{ action = $_.name; status = $_.properties.status } }) }
    } finally {
        if ($inc -and -not $script:S.InMemory['test-closed']) {
            $ip = Get-AbsArm "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)?api-version=$script:SI"
            if ($ip) {
                $cb = @{ etag = $ip.etag; properties = @{ title = $ip.properties.title; severity = $ip.properties.severity; status = 'Closed'; classification = 'Undetermined'; classificationComment = 'abstract-sentinel playbook test' } }
                $c = Invoke-AbsRest -Method PUT -Path "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)?api-version=$script:SI" -Body $cb
                if ($c.Status -lt 300) { Write-AbsOk "Closed incident $($inc.properties.incidentNumber)" }
            }
        }
        $d = Invoke-AbsRest -Method DELETE -Path "$rulePath`?api-version=$script:SI"
        if ($d.Status -lt 300) { Add-AbsRemoved 'alertRule' $rulePath; Write-AbsOk 'Deleted the test rule' } else { Write-AbsCheck "Delete the test rule by hand: $title" }
    }
    return $result
}

# ---------------------------------------------------------------------------------------------------------------------
# The one role this tool grants, and only as an opt-in (settings playbooks.grantSentinelAutomationRole, the flag
# --grant-automation-role, or the menu item): Microsoft Sentinel Automation Contributor for Azure Security Insights on the
# playbooks' resource group, so automation rules can run the playbooks. Every other role is still refused.
# ---------------------------------------------------------------------------------------------------------------------
function Get-AbsAutomationGrantPlan {
    [CmdletBinding()]
    param()
    $sp = Invoke-AbsRest -Method GET -Path "/v1.0/servicePrincipals(appId='$script:SecurityInsightsApp')?`$select=id,displayName" -Resource graph
    $oid = if ($sp.Status -eq 200) { [string]$sp.Json.id } else { '' }
    $scope = Get-AbsRgPath
    return [pscustomobject]@{ Role = 'Microsoft Sentinel Automation Contributor'; RoleId = $script:AutomationContributor; Principal = 'Azure Security Insights'
        AppId = $script:SecurityInsightsApp; ObjectId = $oid; Scope = $scope
        AdminCommand = "az role assignment create --assignee-object-id $(if ($oid) { $oid } else { '<object id of Azure Security Insights>' }) --assignee-principal-type ServicePrincipal --role 'Microsoft Sentinel Automation Contributor' --scope $scope" }
}
function Test-AbsCanAssignRoles {
    # Can the signed-in user create role assignments on the resource group (Owner, User Access Administrator or the like)?
    [CmdletBinding()]
    [OutputType([bool])]
    param()
    $perm = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Authorization/permissions?api-version=2022-04-01"
    foreach ($x in @(Get-AbsList $perm)) {
        $acts = @($x.actions); $not = @($x.notActions)
        if (($acts -contains '*' -or $acts -contains 'Microsoft.Authorization/*' -or $acts -contains 'Microsoft.Authorization/roleAssignments/write' -or $acts -contains 'Microsoft.Authorization/roleAssignments/*') -and
            -not ($not -contains 'Microsoft.Authorization/*/Write' -or $not -contains 'Microsoft.Authorization/roleAssignments/write')) { return $true }
    }
    return $false
}
function Get-AbsAutomationGrantStatus {
    $has = Test-AbsAutomationGrant
    $p = Get-AbsAutomationGrantPlan
    return [pscustomobject]@{ State = $(if ($has) { 'installed' } else { 'not installed' }); Detail = "$($p.Role) for $($p.Principal) on $($script:S.Settings.resourceGroup)$(if (-not $has) { '; automation rules cannot run playbooks until it is granted' })" }
}
function Install-AbsAutomationGrant {
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Connect-AbsAzure | Out-Null
    $p = Get-AbsAutomationGrantPlan
    if (Test-AbsAutomationGrant) { Write-AbsOk "$($p.Principal) already holds $($p.Role) on $($script:S.Settings.resourceGroup)."; Add-AbsStep 'playbooks' 'automation-grant' 'install' 'ok' 'already granted'; return $true }
    Write-AbsPanel -Title 'Grant Sentinel permission to run playbooks' -Rows ([ordered]@{ Role = $p.Role; Principal = "$($p.Principal) (app $($p.AppId), object $($p.ObjectId))"; Scope = $p.Scope })
    if (-not $script:S.Settings.playbooks.grantSentinelAutomationRole -and -not $script:S.InMemory['flag:grant']) {
        if ($script:S.NonInteractive) { Write-AbsCheck 'Not granted: add --grant-automation-role (or set playbooks.grantSentinelAutomationRole) to allow it.'; Write-AbsInfo 'Or an administrator runs:'; Write-AbsOut "    $($p.AdminCommand)"; Add-AbsStep 'playbooks' 'automation-grant' 'install' 'skipped' 'opt-in not given'; return $false }
        if (-not (Read-AbsYesNo 'Grant this one role (an opt-in; this tool grants no other role)' $false)) { Write-AbsInfo 'Not granted. An administrator can run:'; Write-AbsOut "    $($p.AdminCommand)"; Add-AbsStep 'playbooks' 'automation-grant' 'install' 'skipped' 'declined'; return $false }
        $script:S.Settings.playbooks.grantSentinelAutomationRole = $true
    }
    if (-not $p.ObjectId) { Write-AbsFail 'Azure Security Insights was not found in Microsoft Entra ID (Microsoft Sentinel registers it).'; return $false }
    if (-not (Test-AbsCanAssignRoles)) {
        Write-AbsFail "You cannot create role assignments on $($script:S.Settings.resourceGroup) (it needs Owner or User Access Administrator). An administrator can run:"
        Write-AbsOut "    $($p.AdminCommand)"; Add-AbsStep 'playbooks' 'automation-grant' 'install' 'failed' 'no right to assign roles'; return $false
    }
    if (-not (Confirm-AbsChange "grant $($p.Role) to $($p.Principal) on $($p.Scope)")) { Add-AbsStep 'playbooks' 'automation-grant' 'install' 'skipped' 'not confirmed'; return $false }
    if (-not $PSCmdlet.ShouldProcess($p.Scope, 'grant role')) { return $false }
    $name = [guid]::NewGuid().ToString()
    $id = "$($p.Scope)/providers/Microsoft.Authorization/roleAssignments/$name"
    $r = Invoke-AbsRest -Method PUT -Path "$id`?api-version=2022-04-01" -Body @{ properties = @{ roleDefinitionId = "/subscriptions/$($script:S.Account.SubscriptionId)/providers/Microsoft.Authorization/roleDefinitions/$($p.RoleId)"; principalId = $p.ObjectId; principalType = 'ServicePrincipal' } }
    if ($r.Status -ge 300) { Write-AbsFail "Azure refused the grant ($($r.Status)). An administrator can run:"; Write-AbsOut "    $($p.AdminCommand)"; Add-AbsStep 'playbooks' 'automation-grant' 'install' 'failed' $r.Text; return $false }
    $back = $false
    for ($i = 0; $i -lt 6 -and -not $back; $i++) { if ($i) { Start-Sleep -Seconds 10 }; $back = Test-AbsAutomationGrant }
    if (-not $back) { Write-AbsCheck 'The grant was accepted but does not read back yet; role assignments can take a few minutes to show.' }
    Add-AbsCreated 'role-assignment' $id "$($p.Role) for $($p.Principal)"
    Add-AbsStep 'playbooks' 'automation-grant' 'install' 'changed' "$id; read back $back"
    Write-AbsOk "Granted $($p.Role) to $($p.Principal) on $($script:S.Settings.resourceGroup)$(if ($back) { ', read back' })"
    return $true
}
function Remove-AbsAutomationGrant {
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Connect-AbsAzure | Out-Null
    $p = Get-AbsAutomationGrantPlan
    $ra = Invoke-AbsRest -Method GET -Path "$($p.Scope)/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&`$filter=principalId%20eq%20'$($p.ObjectId)'"
    $mine = @(@(Get-AbsList $ra.Json) | Where-Object { $_.properties.roleDefinitionId -like "*/$($p.RoleId)" -and $_.properties.scope -eq $p.Scope })
    if (-not $mine.Count) { Write-AbsOk 'No such grant on the resource group.'; return $true }
    Show-AbsPlan @($mine | ForEach-Object { "Delete  role assignment $($_.name): $($p.Role) for $($p.Principal)" }) 'Preview: removing the grant'
    if (-not (Confirm-AbsChange 'remove the grant (automation rules stop running playbooks here)')) { return $false }
    foreach ($m in $mine) { if ($PSCmdlet.ShouldProcess($m.id, 'delete')) { $d = Invoke-AbsRest -Method DELETE -Path "$($m.id)?api-version=2022-04-01"; if ($d.Status -lt 300) { Add-AbsRemoved 'role-assignment' $m.id } } }
    Add-AbsStep 'playbooks' 'automation-grant' 'remove' 'changed' "$($mine.Count) removed"
    return $true
}
