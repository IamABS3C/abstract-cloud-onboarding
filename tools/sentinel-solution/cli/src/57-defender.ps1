# =====================================================================================================================
# PREVIEW: the Microsoft Defender XDR custom detections (item defender-detections). The template creates them; they are
# objects of the tenant, not Azure resources, so status, keeping one on over an update, and remove go through Microsoft
# Graph (/security/rules/detectionRules, v1.0). That needs CustomDetection.ReadWrite.All: the signed-in engine's token is
# tried, then, at a terminal and when asked for a change, a Microsoft Graph sign-in with that permission.
# =====================================================================================================================
function Test-AbsDetectionItem([object]$Item) { return [bool]($Item.PSObject.Properties['detections'] -and @($Item.detections).Count) }
$script:DetectionScope = 'CustomDetection.ReadWrite.All'
function Invoke-AbsDetectionRest {
    # One call for one detection: {Status, Json}. 401 and 403 mean the permission is missing. With -SignIn and a terminal it then offers
    # the Microsoft Graph sign-in, once a run.
    [CmdletBinding()]
    param([ValidateSet('GET', 'PATCH', 'DELETE')][string]$Method = 'GET', [string]$Id, [AllowNull()][object]$Body = $null, [switch]$SignIn)
    $path = "/v1.0/security/rules/detectionRules/$Id"
    if (-not $script:S.InMemory['defender-signin']) {
        $r = Invoke-AbsRest -Method $Method -Path $path -Body $Body -Resource graph
        if ($r.Status -notin 401, 403 -or -not $SignIn -or $script:S.NonInteractive -or $script:S.WhatIf) { return [pscustomobject]@{ Status = $r.Status; Json = $r.Json } }
        if (-not (Connect-AbsDetectionGraph)) { return [pscustomobject]@{ Status = $r.Status; Json = $null } }
    }
    $a = @{ Method = $Method; Uri = "https://graph.microsoft.com$path"; OutputType = 'PSObject'; SkipHttpErrorCheck = $true; StatusCodeVariable = 'code' }
    if ($null -ne $Body) { $a.Body = ($Body | ConvertTo-Json -Depth 10 -Compress); $a.ContentType = 'application/json' }
    $code = 0
    $j = Invoke-MgGraphRequest @a -ErrorAction Stop
    return [pscustomobject]@{ Status = [int]$code; Json = $j }
}
function Connect-AbsDetectionGraph {
    [CmdletBinding()]
    [OutputType([bool])]
    param()
    if ($script:S.InMemory['defender-signin-refused']) { return $false }
    Write-AbsInfo "Microsoft Graph needs $script:DetectionScope for this. An administrator of the tenant consents to it once."
    if (-not (Read-AbsYesNo "Sign in to Microsoft Graph and ask for $script:DetectionScope" $false)) { $script:S.InMemory['defender-signin-refused'] = $true; return $false }
    if (-not (Import-AbsModuleOnDemand 'Microsoft.Graph.Authentication')) { $script:S.InMemory['defender-signin-refused'] = $true; return $false }
    try { Connect-MgGraph -TenantId $script:S.Account.TenantId -Scopes $script:DetectionScope -NoWelcome -ErrorAction Stop | Out-Null; $script:S.InMemory['defender-signin'] = $true; return $true }
    catch { Write-AbsCheck "The Microsoft Graph sign-in did not complete: $($_.Exception.Message)"; $script:S.InMemory['defender-signin-refused'] = $true; return $false }
}
function Get-AbsDetections {
    # Each detection of the item as Defender has it: state enabled, disabled, autoDisabled, missing, or unknown (not readable).
    [CmdletBinding()]
    param([object]$Item, [switch]$SignIn)
    $blocked = $false
    $rows = foreach ($d in @($Item.detections)) {
        $state = 'unknown'
        if (-not $blocked) {
            try {
                $r = Invoke-AbsDetectionRest -Id $d.id -SignIn:$SignIn
                if ($r.Status -eq 200 -and $r.Json -and $r.Json.PSObject.Properties['status']) { $state = [string]$r.Json.status } elseif ($r.Status -eq 404) { $state = 'missing' } else { $blocked = $true; Write-AbsLog "detection $($d.id): HTTP $($r.Status)" }
            } catch { $blocked = $true; Write-AbsLog "detection $($d.id): $($_.Exception.Message)" }
        }
        [pscustomobject]@{ id = $d.id; name = $d.name; state = $state }
    }
    return , @($rows)
}
function Get-AbsDetectionSummary([object]$Item) {
    $rows = Get-AbsDetections $Item
    if (@($rows | Where-Object state -EQ 'unknown').Count) { return [pscustomobject]@{ Text = "what Defender holds now was not read (needs $script:DetectionScope, or look in the Defender portal: Custom detection rules)"; Missing = $false } }
    $miss = @($rows | Where-Object state -EQ 'missing').Count
    return [pscustomobject]@{ Text = "in Defender: $(@($rows | Where-Object state -EQ 'enabled').Count) on, $(@($rows | Where-Object state -Like '*isabled').Count) off, $miss missing"; Missing = [bool]$miss }
}
function Show-AbsDetectionPlan {
    # Before the question: what Defender holds and what the deployment does to it. Returns the ids that are on now.
    [CmdletBinding()]
    param([object]$Item)
    $rows = Get-AbsDetections $Item -SignIn
    $lines = @(foreach ($d in $rows) {
            switch ($d.state) {
                'missing' { "Create  $($d.name): off" }
                'unknown' { "Create or replace  $($d.name): off" }
                'enabled' { "Replace $($d.name): on now; turned off by the deployment, then back on by this tool" }
                default { "Replace $($d.name): stays off" }
            } })
    Show-AbsPlan $lines 'PREVIEW item: custom detections in Microsoft Defender XDR (objects of the tenant, not of this resource group)'
    Write-AbsCheck 'PREVIEW: not tested in a live Defender tenant. Edits made to these detections in Defender are replaced.'
    if (@($rows | Where-Object state -EQ 'unknown').Count) { Write-AbsCheck "Defender could not be read (needs $script:DetectionScope). If one of these detections is on, this turns it off: turn it on again in the Defender portal afterwards." }
    return @($rows | Where-Object state -EQ 'enabled' | ForEach-Object id)
}
function Restore-AbsDetections {
    # The template always writes off. A detection that was on before the run is turned on again and read back.
    [CmdletBinding()]
    [OutputType([bool])]
    param([object]$Item, [string[]]$Ids)
    $ok = $true
    foreach ($id in $Ids) {
        $name = (@($Item.detections) | Where-Object id -EQ $id).name
        $r = Invoke-AbsDetectionRest -Method PATCH -Id $id -Body @{ status = 'enabled' } -SignIn
        $now = Invoke-AbsDetectionRest -Id $id
        if ($r.Status -lt 300 -and $now.Status -eq 200 -and [string]$now.Json.status -eq 'enabled') { Write-AbsOk "$name`: on again, as before" }
        else { $ok = $false; Write-AbsFail "$name was on and is now off (HTTP $($r.Status)). Turn it on in the Defender portal: Custom detection rules." }
    }
    return $ok
}
function Remove-AbsDetections {
    # Deletes the detections by their ids, whatever the deployment record says: deleting the resource group leaves them.
    [CmdletBinding()]
    [OutputType([bool])]
    param([object]$Item)
    $rows = Get-AbsDetections $Item -SignIn
    if (@($rows | Where-Object state -EQ 'unknown').Count) {
        Write-AbsFail "Defender could not be read, so nothing was removed. It needs $script:DetectionScope and a Defender role such as Security Administrator."
        Write-AbsInfo "By hand, in the Defender portal (Investigation & response > Detection > Custom detection rules), delete: $(@($rows | ForEach-Object name) -join '; ')"
        Add-AbsStep $Item.section $Item.id 'remove' 'failed' 'Defender not readable'
        return $false
    }
    $here = @($rows | Where-Object state -NE 'missing')
    $rec = Get-AbsArm (Get-AbsDeploymentPath $Item)
    if (-not $here.Count -and -not $rec) { Write-AbsOk "$($Item.label): not in Defender and no deployment record, nothing to remove."; Add-AbsStep $Item.section $Item.id 'remove' 'ok' 'not installed'; return $true }
    $lines = @($here | ForEach-Object { "Delete  $($_.name) ($($_.state)) from Defender" })
    if ($rec) { $lines += "Delete  the deployment record $($Item.deployment) (the history entry, not a resource)" }
    Show-AbsPlan $lines "Preview: removing $($Item.label)"
    if ($here.Count) { Write-AbsCheck 'Any change made to these detections in Defender is lost with them. Alerts they raised stay.' }
    if (-not (Confirm-AbsChange "delete $($here.Count) custom detection(s) from Microsoft Defender XDR")) { Add-AbsStep $Item.section $Item.id 'remove' 'skipped' 'not confirmed'; return $false }
    $failed = 0
    foreach ($d in $here) {
        $r = Invoke-AbsDetectionRest -Method DELETE -Id $d.id -SignIn
        $now = Invoke-AbsDetectionRest -Id $d.id
        if (($r.Status -lt 300 -or $r.Status -eq 404) -and $now.Status -eq 404) { Add-AbsRemoved 'customDetection' $d.id 'defender'; Write-AbsOk "Deleted $($d.name)" }
        else { $failed++; Write-AbsFail "Could not delete $($d.name) (HTTP $($r.Status), read back $($now.Status))" }
    }
    # The record stays while a detection does: it is how status finds the item.
    if (-not $failed -and $rec) {
        $x = Invoke-AbsRest -Method DELETE -Path (Get-AbsDeploymentPath $Item) -Wait
        if ($x.Status -lt 300) { Add-AbsRemoved 'deployment' $Item.deployment }
    }
    Add-AbsStep $Item.section $Item.id 'remove' $(if ($failed) { 'failed' } else { 'changed' }) "$($here.Count - $failed) of $($here.Count) deleted"
    return (-not $failed)
}
