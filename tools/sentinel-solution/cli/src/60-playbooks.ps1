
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
    $ra = Invoke-AbsRest -Method GET -Path "$(Get-AbsRgPath)/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&`$filter=assignedTo('$($sp.Json.id)')"
    return [bool](@($ra.Json.value) | Where-Object { $_.properties.roleDefinitionId -like "*/$script:AutomationContributor" })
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
        Write-AbsInfo "Ask an Owner to grant it: az role assignment create --assignee $script:SecurityInsightsApp --role 'Microsoft Sentinel Automation Contributor' --scope $(Get-AbsRgPath), then wait about 10 minutes. This tool never grants roles."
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
        Write-AbsInfo "Ask an Owner to grant it: az role assignment create --assignee $script:SecurityInsightsApp --role 'Microsoft Sentinel Automation Contributor' --scope $(Get-AbsRgPath), then wait about 10 minutes. This tool never grants roles."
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
    $q = "print AbstractInsightId = 'abstract-sentinel-test-$stamp', SrcIpAddr = '203.0.113.10', EventProduct = 'abstract-sentinel test', Title = '$title'"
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
            $inc = @($l.value) | Where-Object { $_.properties.title -like "*$title*" } | Select-Object -First 1
        }
        if (-not $inc) { Write-AbsFail 'No incident in time.'; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'no incident'; return $false }
        Write-AbsOk "Incident $($inc.properties.incidentNumber): $($inc.properties.title)"
        $before = Get-AbsArm "$wf/runs?api-version=2019-05-01&`$top=5"
        $prev = @(@($before.value) | ForEach-Object name)
        $run = Invoke-AbsRest -Method POST -Path "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)/runPlaybook?api-version=2024-04-01-preview" -Body @{ logicAppsResourceId = $wf; tenantId = $script:S.Account.TenantId }
        if ($run.Status -ge 300) { Write-AbsFail "runPlaybook refused ($($run.Status)): $($run.Text)"; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' "runPlaybook $($run.Status)"; return $false }
        $done = $null; $deadline = (Get-Date).AddMinutes(10)
        while (-not $done -and (Get-Date) -lt $deadline) {
            Start-Sleep -Seconds 15
            $l = Get-AbsArm "$wf/runs?api-version=2019-05-01&`$top=5"
            $new = @(@($l.value) | Where-Object { $_.name -notin $prev })
            if ($new -and $new[0].properties.status -notin 'Running', 'Waiting') { $done = $new[0] }
        }
        if (-not $done) { Write-AbsFail 'The run did not finish in time.'; Add-AbsStep 'playbooks' 'playbook-test' 'run' 'failed' 'run timeout'; return $false }
        Write-AbsHeading "Run history: $Playbook run $($done.name)"
        Write-AbsOut ("  status {0}, started {1}, ended {2}" -f $done.properties.status, $done.properties.startTime, $done.properties.endTime)
        $acts = Get-AbsArm "$wf/runs/$($done.name)/actions?api-version=2019-05-01"
        foreach ($x in (@($acts.value) | Sort-Object name)) { Write-AbsOut ('    {0,-50} {1}' -f $x.name, $x.properties.status) }
        $comments = Get-AbsArm "$ws/providers/Microsoft.SecurityInsights/incidents/$($inc.name)/comments?api-version=$script:SI"
        Write-AbsOut "  incident comments after the run: $(@($comments.value).Count)"
        $result = $done.properties.status -eq 'Succeeded'
        Add-AbsStep 'playbooks' 'playbook-test' 'run' $(if ($result) { 'ok' } else { 'warning' }) ("{0} run {1}: {2}; {3} actions; incident {4}" -f $Playbook, $done.name, $done.properties.status, @($acts.value).Count, $inc.properties.incidentNumber)
        $script:S.InMemory['playbook-test'] = [pscustomobject]@{ playbook = $Playbook; run = $done.name; status = $done.properties.status; incident = $inc.properties.incidentNumber
            actions = @(@($acts.value) | Sort-Object name | ForEach-Object { [pscustomobject]@{ action = $_.name; status = $_.properties.status } }) }
    } finally {
        if ($inc) {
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
