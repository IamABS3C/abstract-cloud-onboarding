# =====================================================================================================================
# The fallback table, AbstractEventLogs_CL: whenNeeded (the default for a new setup), always or off. Before a deploy the
# tool shows which events go where under the chosen value, warns plainly when off drops data, and measures the effect on
# the table from the workspace's own rows when it can.
# =====================================================================================================================
function Get-AbsFallbackMode {
    # The value a deploy sends: the setting, or for a settings file written before the choice existed, what its store-once
    # setting meant (empty: the template keeps excludeAsimFromAbstractTable, so nothing changes on a redeploy).
    [CmdletBinding()]
    [OutputType([string])]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings)
    $m = [string]$Settings.intake.fallbackTable
    if ($m -in 'whenNeeded', 'always', 'off') { return $m }
    return ''
}
function Get-AbsEffectiveFallback {
    [CmdletBinding()]
    [OutputType([string])]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings)
    $m = Get-AbsFallbackMode $Settings
    if ($m) { return $m }
    if ($Settings.intake.storeOnce) { return 'whenNeeded' }
    return 'always'
}
function Get-AbsFallbackChoice([string]$Mode) { $script:S.Manifest.form.fallback | Where-Object value -EQ $Mode | Select-Object -First 1 }

function Get-AbsRouting {
    # Which events go where: one row per source of events, with the table it lands in and what the fallback table gets.
    [CmdletBinding()]
    [OutputType([object[]])]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings)
    $s = $Settings
    $mode = Get-AbsEffectiveFallback $s
    $rows = [System.Collections.Generic.List[object]]::new()
    $fam = @($s.intake.families)
    $main = $s.intake.dataCollectionRuleName
    foreach ($v in @($s.intake.vendors)) {
        $row = $script:S.Manifest.form.vendors | Where-Object option -EQ $v | Select-Object -First 1
        if (-not $row) { continue }
        $rule = if ($row.family -in $fam) { "$main-$($row.family)" } else { $main }
        $fb = switch ($mode) { 'always' { 'every event, as well' } 'whenNeeded' { "what its tables leave out: $($row.gap)" } 'off' { "nothing; not stored: $($row.gap)" } }
        $rows.Add([pscustomobject]@{ source = $row.label; rule = $rule; goesTo = (@($row.tables) -join ', '); fallback = $fb; dropped = $(if ($mode -eq 'off') { $row.gap } else { '' }) })
    }
    $asim = @($s.intake.asim | Where-Object { $_ -and $_ -ne 'none' })
    if ($asim.Count) {
        $names = if ($asim -contains 'all' -or $asim -contains '*') { 'every ASIM schema' } else { $asim -join ', ' }
        $fb = switch ($mode) { 'always' { 'every event, as well' } 'whenNeeded' { 'none of the mapped events' } 'off' { 'nothing' } }
        $rows.Add([pscustomobject]@{ source = "Events an ASIM schema maps ($names)"; rule = $main; goesTo = 'the ASim table of the schema'; fallback = $fb; dropped = '' })
    }
    if ($s.intake.lakeTable -and @($s.intake.lakeCategories).Count) {
        $rows.Add([pscustomobject]@{ source = "Categories $(@($s.intake.lakeCategories) -join ', ')"; rule = $main; goesTo = $s.intake.lakeTable; fallback = 'nothing (the lake table takes them instead)'; dropped = '' })
    }
    $rest = switch ($mode) { 'off' { 'nothing; not stored' } default { 'AbstractEventLogs_CL' } }
    $rows.Add([pscustomobject]@{ source = 'Every other source you send'; rule = $main; goesTo = $(if ($mode -eq 'off') { '(none)' } else { 'AbstractEventLogs_CL' }); fallback = $rest; dropped = $(if ($mode -eq 'off') { 'every source with no vendor, family, ASim or lake table' } else { '' }) })
    return , @($rows)
}
function Get-AbsFallbackWarning {
    # The plain warning for off, naming the selected sources it affects. Empty for the other two.
    [CmdletBinding()]
    [OutputType([string[]])]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings)
    if ((Get-AbsEffectiveFallback $Settings) -ne 'off') { return @() }
    $lines = @('Fallback table off: data with no vendor table, family table, ASim table or lake table will not be stored.',
        'AbstractEventLogs_CL is still created, and stays empty. Affected:')
    foreach ($r in (Get-AbsRouting $Settings)) { if ($r.dropped) { $lines += "  - $($r.source): $($r.dropped)" } }
    if (-not @($Settings.intake.asim | Where-Object { $_ -and $_ -ne 'none' }).Count) { $lines += '  - No ASIM schema is selected, so no event is mapped to an ASim table.' }
    if (-not (@($Settings.intake.vendors) -contains 'asim-alert')) { $lines += '  - Abstract findings: ASIM Alert is not selected.' }
    return $lines
}
function Test-AbsFallbackStores {
    # Off with nothing else on the main rule: the template refuses it, so the tool refuses it first, with the same words.
    [CmdletBinding()]
    [OutputType([string])]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings)
    $s = $Settings
    if ((Get-AbsEffectiveFallback $s) -ne 'off') { return '' }
    $mainVendors = @(@($s.intake.vendors) | Where-Object { $v = $_; $row = $script:S.Manifest.form.vendors | Where-Object option -EQ $v; $row -and $row.family -notin @($s.intake.families) })
    $asim = @($s.intake.asim | Where-Object { $_ -and $_ -ne 'none' }).Count
    $lake = $s.intake.lakeTable -and @($s.intake.lakeCategories).Count
    if (-not $mainVendors.Count -and -not $asim -and -not $lake) {
        return 'Fallback table off leaves the main Data Collection Rule with no dataflow, so nothing would be stored. Choose ASIM schemas, a vendor table on the main rule or a lake table, or use When no other table takes the event.'
    }
    return ''
}

function Measure-AbsFallbackVolume {
    # The effect on AbstractEventLogs_CL, measured from its rows of the last 7 days: what the selected main-rule vendor
    # tables would take out of it, and what is left. Returns $null when the table cannot be read (no workspace, no rows).
    [CmdletBinding()]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings)
    $s = $Settings
    $w = $null
    try { $w = Get-AbsWorkspace } catch { $w = $null }
    if (-not $w) { return $null }
    $sel = @(foreach ($v in @($s.intake.vendors)) { $row = $script:S.Manifest.form.vendors | Where-Object option -EQ $v; if ($row -and $row.select) { "($($row.select))" } })
    $cond = if ($sel.Count) { $sel -join ' or ' } else { 'false' }
    $q = "AbstractEventLogs_CL | where TimeGenerated > ago(7d) | extend _mapped = ($cond) | summarize Rows=count(), GB=sum(_BilledSize)/1e9, MappedRows=countif(_mapped), MappedGB=sumif(_BilledSize, _mapped)/1e9"
    $res = @(Invoke-AbsBusy 'Measuring AbstractEventLogs_CL over the last 7 days' { Invoke-AbsLogQuery -WorkspaceId $w.id -CustomerId $w.properties.customerId -Query $q })
    if (-not $res.Count -or [long]$res[0].Rows -eq 0) { return $null }
    $r = $res[0]
    return [pscustomobject]@{ days = 7; rows = [long]$r.Rows; gb = [double]$r.GB; mappedRows = [long]$r.MappedRows; mappedGb = [double]$r.MappedGB
        otherRows = [long]$r.Rows - [long]$r.MappedRows; otherGb = [double]$r.GB - [double]$r.MappedGB }
}
function Show-AbsRouting {
    # The routing table before a deploy, the warning for off, and the measured volume effect when it can be measured.
    [CmdletBinding()]
    param([System.Collections.IDictionary]$Settings = $script:S.Settings, [switch]$Measure)
    $mode = Get-AbsEffectiveFallback $Settings
    $c = Get-AbsFallbackChoice $mode
    Write-AbsHeading "Where events go (fallback table: $(if ($c) { $c.label } else { $mode }))"
    $rows = Get-AbsRouting $Settings
    Write-AbsTable -Rows @($rows | Select-Object source, rule, goesTo, @{ n = 'fallback table'; e = { $_.fallback } }) -Columns 'source', 'rule', 'goesTo', 'fallback table'
    if (-not (Get-AbsFallbackMode $Settings)) { Write-AbsInfo "No fallback table value in the settings: the deployment keeps what Store each event once says ($mode), as an earlier deployment did." }
    $warn = @(Get-AbsFallbackWarning $Settings)
    if ($warn.Count) { Write-AbsWarnBox $warn }
    $block = Test-AbsFallbackStores $Settings
    if ($block) { Write-AbsFail $block }
    if (-not $Measure) { return }
    $m = $null
    try { $m = Measure-AbsFallbackVolume $Settings } catch { Write-AbsLog "volume not measured: $($_.Exception.Message)" }
    if (-not $m) { Write-AbsInfo 'Volume effect: not measurable yet (no workspace, or no rows in AbstractEventLogs_CL in the last 7 days).'; return }
    $perDay = { param($gb) '{0:N2} GB a day' -f ($gb / 7) }
    Write-AbsInfo ("Measured over the last 7 days of AbstractEventLogs_CL: {0:N0} rows, {1}." -f $m.rows, (& $perDay $m.gb))
    switch ($mode) {
        'whenNeeded' { Write-AbsInfo ("When no other table takes the event: about {0} ({1:N0} rows) of what the table holds today would go to the selected vendor tables and leave it (measured with their selection, ASIM not counted)." -f (& $perDay $m.mappedGb), $m.mappedRows) }
        'always' { Write-AbsInfo 'Always: the table keeps every event, so its volume does not drop; each mapped event is also in its own table.' }
        'off' { Write-AbsCheck ("Off: about {0} ({1:N0} rows) that no selected vendor table takes would not be stored (an upper bound: events an ASIM schema maps are stored in their ASim table)." -f (& $perDay $m.otherGb), $m.otherRows) }
    }
    $script:S.InMemory['fallback-volume'] = $m
}
function Read-AbsFallbackChoice {
    # The menu question, with the warning for off and the routing table.
    [CmdletBinding()]
    param()
    $s = $script:S.Settings
    Write-AbsInfo $script:S.Manifest.form.texts.fallbackTable
    $cur = Get-AbsEffectiveFallback $s
    $choices = @($script:S.Manifest.form.fallback | ForEach-Object { [pscustomobject]@{ value = $_.value; label = "$($_.label): $($_.text)" } })
    $d = [Math]::Max(1, [array]::IndexOf(@(Get-AbsList $choices), $cur) + 1)
    $pick = Show-AbsScreen -Title 'Fallback table (AbstractEventLogs_CL)' -Choices $choices -Default $d -Help $script:S.Manifest.form.texts.fallbackTable
    if ($pick -eq '__back__') { return }
    $s.intake.fallbackTable = $pick
    $s.intake.storeOnce = $pick -eq 'whenNeeded'
    Show-AbsRouting -Settings $s
    if ($pick -eq 'off' -and -not (Read-AbsYesNo 'Store data with no vendor or family table nowhere' $false)) {
        $s.intake.fallbackTable = 'whenNeeded'; $s.intake.storeOnce = $true
        Write-AbsOk 'Kept When no other table takes the event.'
    }
}
