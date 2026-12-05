
# =====================================================================================================================
# 9. Discovery: the inventory, the SOC assessment queries and the export. The Discovery workbook and the in-Azure run are
# template items (50-templates.ps1).
# =====================================================================================================================
function Get-AbsDiscoveryFolder {
    $f = $script:S.Settings.discovery.outputFolder
    if (-not [IO.Path]::IsPathRooted($f)) { $f = Join-Path (Get-Location) $f }
    if (-not (Test-Path -LiteralPath $f)) { New-Item -ItemType Directory -Path $f -Force | Out-Null }
    return $f
}
function Get-AbsToolFile([string]$Name) {
    $e = @($script:S.Manifest.files) | Where-Object path -EQ $Name | Select-Object -First 1
    if (-not $e) { throw "$Name is not in the manifest." }
    return (Get-AbsRemoteFile -Base $script:S.ManifestSource -RelativePath "_cli/abstract-sentinel/$Name" -Sha256 $e.sha256)
}
function Invoke-AbsInventory {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $s = $script:S.Settings
    if (-not (Test-AbsCommand az)) { Write-AbsFail 'The inventory runs through the Azure CLI (az rest). Install the Azure CLI, or run the inventory inside Azure (discovery-azure).'; Add-AbsStep 'discovery' 'inventory' 'run' 'failed' 'no Azure CLI'; return $false }
    if (-not (Get-AbsWorkspace)) { Write-AbsFail "Workspace $($s.workspace.name) is not in $($s.resourceGroup)."; Add-AbsStep 'discovery' 'inventory' 'run' 'failed' 'no workspace'; return $false }
    $script = Get-AbsToolFile 'Get-SentinelInventory.ps1'
    $out = Join-Path (Get-AbsDiscoveryFolder) ('inventory-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))
    Write-AbsHeading 'Sentinel inventory'
    Write-AbsInfo "Reads workspace $($s.workspace.name) over $($s.discovery.days) days. It changes nothing in Azure. Output: $out"
    $started = Get-Date
    $pwsh = (Get-Process -Id $PID).Path
    & $pwsh -NoProfile -File $script -SubscriptionId $script:S.Account.SubscriptionId -ResourceGroup $s.resourceGroup -WorkspaceName $s.workspace.name -Days ([int]$s.discovery.days) -OutDir $out 2>&1 | ForEach-Object { Write-AbsLog "inventory: $_" }
    $code = $LASTEXITCODE
    $files = @(Get-ChildItem -LiteralPath $out -File -ErrorAction SilentlyContinue)
    $ok = $code -eq 0 -and $files.Count
    $summary = Join-Path $out 'summary.json'
    $detail = "$($files.Count) files in $out, $([int]((Get-Date) - $started).TotalSeconds) s"
    if (Test-Path -LiteralPath $summary) { $sj = Get-Content -LiteralPath $summary -Raw | ConvertFrom-Json -Depth 20; if ($sj.PSObject.Properties['read_errors']) { $detail += ", read errors $(@($sj.read_errors).Count)" } }
    Add-AbsStep 'discovery' 'inventory' 'run' $(if ($ok) { 'ok' } else { 'failed' }) $detail
    if ($ok) { Write-AbsOk "Inventory written: $detail" } else { Write-AbsFail "The inventory stopped (exit $code). See the log." }
    $script:S.InMemory['inventory'] = $out
    return [bool]$ok
}
function Get-AbsAssessmentQuery {
    # The assessment queries, from the workbook team's catalog (assessment.json: entries with engine la, arg or arm, a control
    # query and what an empty answer means) or, before it exists, from queries.kql (blocks headed "// @query <id> <name> engine=la").
    [CmdletBinding()]
    param()
    $file = if ($script:S.Manifest.PSObject.Properties['assessment']) { $script:S.Manifest.assessment.file } else { 'assessment.kql' }
    $path = Get-AbsToolFile $file
    if ($file -like '*.json') {
        $c = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json -Depth 100
        $script:S.InMemory['assessment-defaults'] = $c.defaults
        return @($c.entries | ForEach-Object {
                [pscustomobject]@{ Id = $_.id; Name = $_.title; Engine = $_.engine; Query = $_.query; Control = $(if ($_.PSObject.Properties['control']) { $_.control } else { $null })
                    EmptyMeans = $(if ($_.PSObject.Properties['empty_means']) { $_.empty_means } else { '' }); Group = $_.workbook } })
    }
    $text = Get-Content -LiteralPath $path -Raw
    $out = [System.Collections.Generic.List[object]]::new()
    $cur = $null
    foreach ($line in ($text -split "`n")) {
        if ($line -match '^//\s*@query\s+(\S+)\s+(\S+)(.*)$') {
            if ($cur) { $out.Add($cur) }
            $engine = if ($Matches[3] -match 'engine=(\w+)') { $Matches[1] } else { 'la' }
            $cur = [pscustomobject]@{ Id = $Matches[1]; Name = $Matches[2]; Engine = $engine; Lines = [System.Collections.Generic.List[string]]::new() }
            continue
        }
        if ($cur -and $line -match '^// -{5,}') { $out.Add($cur); $cur = $null; continue }
        if ($cur -and $line -notmatch '^\s*//') { $cur.Lines.Add($line) }
    }
    if ($cur) { $out.Add($cur) }
    return @($out | ForEach-Object { [pscustomobject]@{ Id = $_.Id; Name = $_.Name; Engine = $_.Engine; Query = (($_.Lines -join "`n").Trim()); Control = $null; EmptyMeans = ''; Group = 'queries' } } | Where-Object Query)
}
function Resolve-AbsPlaceholder {
    # The catalog's placeholders: {Workspace}, {Subscription}, {TimeRange}, {TimeRange:start}, {TimeRange:end} and the model values.
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Text, [object]$Workspace)
    $d = $script:S.InMemory['assessment-defaults']
    $days = "$([int]$script:S.Settings.discovery.days)d"
    $v = @{ '{Workspace}' = $Workspace.id; '{Subscription}' = "/subscriptions/$($script:S.Account.SubscriptionId)"; '{TimeRange:start}' = "ago($days)"; '{TimeRange:end}' = 'now()'
        '{TimeRange}' = "> ago($days)"; '{PricePerGB}' = $(if ($d) { $d.PricePerGB } else { '4.3' }); '{ReductionPct}' = $(if ($d) { $d.ReductionPct } else { '30' }); '{KeepPct}' = $(if ($d) { $d.KeepPct } else { '20' }) }
    $t = $Text
    foreach ($k in ($v.Keys | Sort-Object Length -Descending)) { $t = $t.Replace($k, [string]$v[$k]) }
    return $t
}
function Invoke-AbsArmTableQuery {
    # A workbook ARM query: GET the path, then take tablePath and the columns' JSON paths.
    [CmdletBinding()]
    param([object]$Spec, [object]$Workspace)
    $path = Resolve-AbsPlaceholder $Spec.path $Workspace
    $qs = @($Spec.urlParams | ForEach-Object { "$($_.key)=$([uri]::EscapeDataString((Resolve-AbsPlaceholder $_.value $Workspace)))" }) -join '&'
    $r = Invoke-AbsRest -Method GET -Path ("$path" + $(if ($qs) { "?$qs" } else { '' }))
    if ($r.Status -ne 200) { throw "ARM HTTP $($r.Status)" }
    $tr = @($Spec.transformers)[0].settings
    # A small JSON path: name, name[*] (every element), and a filter [?(...)] taken as every element. Missing parts give $null.
    $get = {
        param($o, $p)
        foreach ($seg in ($p -replace '^\$\.?', '' -replace '\[\?\([^\]]*\)\]', '[*]' -split '\.' | Where-Object { $_ })) {
            if ($null -eq $o) { break }
            $all = $seg.EndsWith('[*]'); $name = $seg -replace '\[\*\]$', ''
            $next = @(foreach ($x in @($o)) { if ($null -ne $x -and $x.PSObject.Properties[$name]) { $x.$name } })
            if ($all) { $next = @($next | ForEach-Object { $_ }) }
            $o = if ($next.Count -eq 1 -and -not $all) { $next[0] } elseif ($next.Count) { $next } else { $null }
        }
        if ($o -is [array] -and $o.Count -and $o[0] -isnot [psobject]) { $o -join ', ' } else { $o }
    }
    # A filter that compares a field with text ([?(@.a.b == 'x')]) keeps only the rows whose field equals it; any other
    # filter is taken as every element, as before.
    $eq = [regex]::Match([string]$tr.tablePath, '^\$\.value\[\?\(@\.([\w.]+)\s*==\s*''([^'']*)''\)\]$')
    $rows = & $get $r.Json $tr.tablePath
    if ($eq.Success) { $f = $eq.Groups[1].Value; $want = $eq.Groups[2].Value; $rows = @(@($r.Json.value) | Where-Object { [string](& $get $_ ('$.' + $f)) -eq $want }) }
    if ($rows -is [string]) { $rows = @() }
    return @(@($rows) | Where-Object { $null -ne $_ } | ForEach-Object { $row = $_; $h = [ordered]@{}; foreach ($c in $tr.columns) { $v = & $get $row $c.path; $h[$c.columnid] = if ($v -is [psobject] -and $v -isnot [string] -and $v -isnot [ValueType]) { $v | ConvertTo-Json -Depth 5 -Compress } else { $v } }; [pscustomobject]$h })
}
function Invoke-AbsAssessmentOne {
    [CmdletBinding()]
    param([object]$Query, [object]$Workspace, [object]$Text)
    switch ($Query.Engine) {
        'arg' {
            $g = Invoke-AbsRest -Method POST -Path '/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01' -Body @{ subscriptions = @($script:S.Account.SubscriptionId); query = (Resolve-AbsPlaceholder $Text $Workspace); options = @{ resultFormat = 'objectArray'; '$top' = 1000 } }
            if ($g.Status -ne 200) { throw "Resource Graph HTTP $($g.Status)" }
            return @($g.Json.data)
        }
        'arm' { return @(Invoke-AbsArmTableQuery -Spec $Text -Workspace $Workspace) }
        default { return @(Invoke-AbsLogQuery -WorkspaceId $Workspace.id -CustomerId $Workspace.properties.customerId -Query (Resolve-AbsPlaceholder $Text $Workspace)) }
    }
}
function Invoke-AbsAssessment {
    [CmdletBinding()]
    param([string[]]$Only = @())
    Connect-AbsAzure | Out-Null
    $w = Get-AbsWorkspace
    if (-not $w) { Write-AbsFail "Workspace $($script:S.Settings.workspace.name) is not in $($script:S.Settings.resourceGroup)."; Add-AbsStep 'discovery' 'assessment' 'run' 'failed' 'no workspace'; return $false }
    $all = @(Get-AbsAssessmentQuery)
    $qs = @($all | Where-Object Engine -In 'la', 'arg', 'arm')
    $skipped = $all.Count - $qs.Count
    if ($Only.Count) { $qs = @($qs | Where-Object { $_.Id -in $Only -or $_.Name -in $Only }) }
    $out = Join-Path (Get-AbsDiscoveryFolder) ('assessment-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))
    New-Item -ItemType Directory -Path $out -Force | Out-Null
    Write-AbsHeading 'SOC assessment'
    Write-AbsInfo "$($qs.Count) queries (Log Analytics, Resource Graph and Azure reads) on $($w.name); they read and change nothing. Results: $out"
    if ($skipped) { Write-AbsInfo "$skipped workbook-only step(s) that join other results are left to the workbook." }
    $rows = @()
    foreach ($q in $qs) {
        try {
            $res = @(Invoke-AbsAssessmentOne -Query $q -Workspace $w -Text $q.Query)
            if (-not $res.Count) { $res = @(Invoke-AbsAssessmentOne -Query $q -Workspace $w -Text $q.Query) }   # a zero is checked twice
            $note = ''
            if (-not $res.Count -and $q.Control) {
                $ctl = @(Invoke-AbsAssessmentOne -Query ([pscustomobject]@{ Engine = $(if ($q.Engine -eq 'arm') { 'la' } else { $q.Engine }) }) -Workspace $w -Text $q.Control)
                $note = if ($ctl.Count) { "empty, and the control query answered: $($q.EmptyMeans)" } else { 'empty, and the control query answered nothing too: this zero is not proven' }
            }
            $base = Join-Path $out ("$($q.Id)" -replace '[^A-Za-z0-9_-]', '_')
            $res | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath "$base.json" -Encoding utf8
            if ($res.Count) { $res | Export-Csv -LiteralPath "$base.csv" -NoTypeInformation }
            $rows += [pscustomobject]@{ id = $q.Id; title = $q.Name; engine = $q.Engine; rows = $res.Count; state = 'ok'; note = $note }
            if ($res.Count) { Write-AbsOk ('{0,-22} {1} rows  {2}' -f $q.Id, $res.Count, $q.Name) } else { Write-AbsInfo ('{0,-22} 0 rows  {1}  ({2})' -f $q.Id, $q.Name, $(if ($note) { $note } else { 'no control query' })) }
        } catch {
            $rows += [pscustomobject]@{ id = $q.Id; title = $q.Name; engine = $q.Engine; rows = 0; state = "error: $($_.Exception.Message)"; note = '' }
            Write-AbsCheck "$($q.Id) $($q.Name): $($_.Exception.Message)"
        }
    }
    $rows | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $out 'index.json') -Encoding utf8
    $script:S.InMemory['assessment'] = $out
    $failed = @($rows | Where-Object state -NE 'ok').Count
    $src = if ($script:S.Manifest.PSObject.Properties['assessment']) { $script:S.Manifest.assessment.source } else { '' }
    Add-AbsStep 'discovery' 'assessment' 'run' $(if ($failed) { 'warning' } else { 'ok' }) ("{0} queries, {1} with rows, {2} failed, from {3}" -f $qs.Count, @($rows | Where-Object rows -GT 0).Count, $failed, $src)
    return $true
}
function Get-AbsCompareScript {
    # compare.py lives in the repository (tools/sentinel-discovery), beside the templates a checkout reads.
    $base = $script:S.ManifestSource
    if (Test-AbsIsUrl $base) { return $null }
    $c = Join-Path $base '../../tools/sentinel-discovery/compare.py'
    if (Test-Path -LiteralPath $c) { return (Resolve-Path -LiteralPath $c).Path }
    return $null
}
function Invoke-AbsCompare {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    $w = Get-AbsWorkspace
    if (-not $w) { Write-AbsFail "Workspace $($script:S.Settings.workspace.name) is not in $($script:S.Settings.resourceGroup)."; Add-AbsStep 'discovery' 'compare' 'run' 'failed' 'no workspace'; return $false }
    $py = @('python3', 'python') | Where-Object { Test-AbsCommand $_ } | Select-Object -First 1
    $script = Get-AbsCompareScript
    if (-not $py -or -not $script) {
        Write-AbsCheck 'The comparison report needs Python 3 and a copy of this repository: run abstract-sentinel from a checkout (--base <checkout>/templates/azure). The assessment item runs the same queries without them.'
        Add-AbsStep 'discovery' 'compare' 'run' 'skipped' $(if (-not $py) { 'no Python 3' } else { 'not run from a repository checkout' })
        return $false
    }
    if (-not (Test-AbsCommand az)) { Write-AbsFail 'The comparison report reads Azure through the Azure CLI (az login).'; Add-AbsStep 'discovery' 'compare' 'run' 'failed' 'no Azure CLI'; return $false }
    $out = Join-Path (Get-AbsDiscoveryFolder) ('compare-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))
    $d = $script:S.InMemory['assessment-defaults']
    Write-AbsHeading 'Assessment and comparison report'
    Write-AbsInfo "Runs $script over $($w.name) for $($script:S.Settings.discovery.days) days. It reads and changes nothing. Output: $out"
    $started = Get-Date
    & $py $script --workspace-resource $w.id --days ([int]$script:S.Settings.discovery.days) --out-dir $out 2>&1 | ForEach-Object { Write-AbsLog "compare: $_" }
    $code = $LASTEXITCODE
    $html = Join-Path $out 'assessment.html'; $json = Join-Path $out 'assessment.json'
    $ok = $code -eq 0 -and (Test-Path -LiteralPath $html) -and (Test-Path -LiteralPath $json)
    Add-AbsStep 'discovery' 'compare' 'run' $(if ($ok) { 'ok' } else { 'failed' }) "exit $code, $([int]((Get-Date) - $started).TotalSeconds) s, $out"
    if ($ok) { Write-AbsOk "Wrote $html and $json" } else { Write-AbsFail "The comparison stopped (exit $code). See the log." }
    $null = $d
    return [bool]$ok
}
function Export-AbsDiscovery {
    [CmdletBinding(SupportsShouldProcess)]
    param()
    $root = Get-AbsDiscoveryFolder
    $parts = @(Get-ChildItem -LiteralPath $root -Directory | Where-Object Name -Match '^(inventory|assessment|compare)-')
    if (-not $parts) { Write-AbsCheck "Nothing to export in $root yet: run the inventory or the assessment before exporting."; Add-AbsStep 'discovery' 'export' 'run' 'skipped' 'nothing to export'; return $false }
    $zip = Join-Path $root ('abstract-sentinel-discovery-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ') + '.zip')
    if (-not $PSCmdlet.ShouldProcess($zip, 'write zip')) { return $false }
    Compress-Archive -Path ($parts | ForEach-Object FullName) -DestinationPath $zip -Force
    Add-AbsStep 'discovery' 'export' 'run' 'ok' "$zip ($($parts.Count) folders)"
    Write-AbsOk "Wrote $zip. Send it to Abstract; it holds no secret."
    return $true
}

# =====================================================================================================================
# D. Diagnose (read-only): installed versus catalog, data flowing per table, rule errors, rule health, playbook runs.
# =====================================================================================================================
function Invoke-AbsDiagnose {
    [CmdletBinding()]
    param()
    Connect-AbsAzure | Out-Null
    Write-AbsHeading 'D. Diagnose (reads Azure, changes nothing)'
    $w = Get-AbsWorkspace
    Write-AbsHeading 'Installed versus the catalog'
    foreach ($i in (Get-AbsItem | Where-Object kind -EQ 'template' | Where-Object section -In 'intake', 'content', 'playbooks')) {
        $st = Get-AbsTemplateStatus $i
        if ($st.State -eq 'not installed') { continue }
        if ($st.State -eq 'installed') { Write-AbsOk "$($i.id): $($st.Detail)" } else { Write-AbsCheck "$($i.id): $($st.State), $($st.Detail)" }
    }
    if (-not $w) { Write-AbsCheck 'No workspace: the data checks are skipped.'; Add-AbsStep 'diagnose' 'all' 'status' 'warning' 'no workspace'; return $true }
    Write-AbsHeading 'Workbooks'
    $wbs = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/workbooks?api-version=2023-06-01&category=sentinel"
    $mine = @(@($wbs.value) | Where-Object { $_.properties.displayName -like 'Abstract Security*' } | ForEach-Object { $_.properties.displayName } | Sort-Object)
    $want = @(Get-AbsItem -Section 'content' | Where-Object { $_.id -like 'workbook-*' })
    if ($mine) { foreach ($m in $mine) { Write-AbsOk $m } } else { Write-AbsCheck 'No Abstract workbook in this resource group.' }
    if ($mine -and $mine.Count -lt $want.Count) { Write-AbsInfo "$($mine.Count) of the $($want.Count) Abstract workbooks are installed; the links between them open once all are (6. Content, workbook)." }
    Write-AbsHeading 'Data Collection Rules'
    $tables = [System.Collections.Generic.List[string]]::new(); $tables.Add('AbstractEventLogs_CL')
    $rules = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Insights/dataCollectionRules?api-version=2023-03-11"
    foreach ($r in @($rules.value)) {
        $streams = @($r.properties.dataFlows | ForEach-Object { @($_.outputStream) } | Where-Object { $_ } | Sort-Object -Unique)
        if ($r.properties.provisioningState -eq 'Succeeded') { Write-AbsOk "$($r.name): writes $($streams -join ', ')" } else { Write-AbsCheck "$($r.name): $($r.properties.provisioningState)" }
        foreach ($st in $streams) { $t = $st -replace '^(Custom|Microsoft)-', ''; if (-not $tables.Contains($t)) { $tables.Add($t) } }
    }
    Write-AbsHeading 'Data flowing (last 24 hours)'
    Write-AbsInfo 'A table with no rows is checked twice. No rows is not proof nothing was sent: new data takes minutes to show, and Abstract sends the sources routed to this destination, no others.'
    $flow = @()
    foreach ($t in $tables) {
        $q = "$t | where TimeGenerated > ago(24h) | summarize Rows=count(), Last=max(TimeGenerated)"
        $res = @(Invoke-AbsLogQuery -WorkspaceId $w.id -CustomerId $w.properties.customerId -Query $q)
        if (-not $res.Count -or [long]$res[0].Rows -eq 0) { Start-Sleep -Seconds 2; $res = @(Invoke-AbsLogQuery -WorkspaceId $w.id -CustomerId $w.properties.customerId -Query $q) }
        $n = if ($res.Count) { [long]$res[0].Rows } else { 0 }
        $flow += [pscustomobject]@{ table = $t; rows = $n; last = $(if ($res.Count) { $res[0].Last } else { '' }) }
        if ($n -gt 0) { Write-AbsOk ('{0}: {1} rows, last {2}' -f $t, $n, $res[0].Last) } else { Write-AbsCheck "${t}: no rows in 24 hours" }
    }
    Write-AbsHeading 'Ingestion errors (DCRLogErrors)'
    $err = @(Invoke-AbsLogQuery -WorkspaceId $w.id -CustomerId $w.properties.customerId -Query 'DCRLogErrors | where TimeGenerated > ago(24h) | summarize Errors=count() by InputStreamId, OperationName | take 10')
    if (-not $err.Count) { Write-AbsOk 'No rows in DCRLogErrors in 24 hours' } else { foreach ($e in $err) { Write-AbsCheck ("{0} {1}: {2}" -f $e.InputStreamId, $e.OperationName, $e.Errors) } }
    Write-AbsHeading 'Analytics rules'
    $ar = Get-AbsArm "$($w.id)/providers/Microsoft.SecurityInsights/alertRules?api-version=2024-09-01"
    $mine = @(@($ar.value) | Where-Object { $_.properties.PSObject.Properties['displayName'] -and $_.properties.displayName -like 'Abstract Security*' })
    if (-not $mine) { Write-AbsCheck 'No Abstract analytics rule installed.' }
    foreach ($x in $mine) { if ($x.properties.enabled) { Write-AbsOk "$($x.properties.displayName): on" } else { Write-AbsInfo "$($x.properties.displayName): installed off" } }
    $health = @(Invoke-AbsLogQuery -WorkspaceId $w.id -CustomerId $w.properties.customerId -Query "SentinelHealth | where TimeGenerated > ago(24h) and SentinelResourceKind == 'AnalyticsRule' and SentinelResourceName startswith 'Abstract Security' | summarize Runs=count(), Failures=countif(Status != 'Success') by SentinelResourceName")
    if ($health.Count) { foreach ($h in $health) { if ([long]$h.Failures -gt 0) { Write-AbsCheck "$($h.SentinelResourceName): $($h.Failures) failed of $($h.Runs) runs" } else { Write-AbsOk "$($h.SentinelResourceName): $($h.Runs) runs, none failed" } } }
    else { Write-AbsInfo 'SentinelHealth has no rule runs for Abstract rules in 24 hours (health monitoring may be off, or the rules are off).' }
    Write-AbsHeading 'Playbook runs'
    foreach ($p in 'Abstract-Enrich-Incident', 'Abstract-Verdict', 'Abstract-Tune-At-Source') {
        $runs = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Logic/workflows/$p/runs?api-version=2019-05-01&`$top=5"
        if (-not $runs) { continue }
        $v = @($runs.value)
        if (-not $v) { Write-AbsInfo "${p}: no runs yet"; continue }
        $line = ($v | ForEach-Object { "$($_.properties.status) $($_.properties.startTime)" }) -join '; '
        if (@($v | Where-Object { $_.properties.status -eq 'Failed' }).Count) { Write-AbsCheck "${p}: $line" } else { Write-AbsOk "${p}: $line" }
    }
    $script:S.InMemory['diagnose'] = $flow
    Add-AbsStep 'diagnose' 'all' 'status' 'ok' ("{0} tables, {1} with rows; {2} DCR error groups" -f $flow.Count, @($flow | Where-Object rows -GT 0).Count, $err.Count)
    return $true
}
