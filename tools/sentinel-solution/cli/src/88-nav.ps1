# =====================================================================================================================
# Navigation. Every screen draws the status bar (account, subscription, workspace) and the breadcrumb, and takes the same
# keys wherever it is:
#   B Back    M Main menu    S Settings    W Save settings    ? Help    Q Quit    /text Filter the list
# With PwshSpectreConsole the choices are a searchable selection prompt with the same entries at the bottom. Screens are a
# stack: the breadcrumb is the stack, Back leaves the screen, Main menu and Quit unwind it (Test-AbsNav).
# =====================================================================================================================
$script:NavKeys = [ordered]@{ B = 'back'; M = 'main'; S = 'settings'; W = 'save'; '?' = 'help'; H = 'help'; Q = 'quit' }
$script:NavLabels = [ordered]@{ back = 'Back'; main = 'Main menu'; settings = 'Settings'; save = 'Save settings'; help = 'Help'; quit = 'Quit' }

function New-AbsNav([string]$Kind) { [System.InvalidOperationException]::new("abs-nav:$Kind") }
function Test-AbsNav {
    [CmdletBinding()]
    [OutputType([bool])]
    param([object]$ErrorRecord, [string]$Kind = '')
    $m = if ($ErrorRecord -is [System.Management.Automation.ErrorRecord]) { $ErrorRecord.Exception.Message } else { [string]$ErrorRecord }
    return ($m -like 'abs-nav:*') -and (-not $Kind -or $m -eq "abs-nav:$Kind")
}
function Enter-AbsScreen([string]$Name) { $script:S.Nav.Add($Name); Write-AbsLog "screen > $(Get-AbsBreadcrumb)" }
function Exit-AbsScreen { if ($script:S.Nav.Count) { $script:S.Nav.RemoveAt($script:S.Nav.Count - 1) } }
function Get-AbsBreadcrumb {
    [CmdletBinding()]
    [OutputType([string])]
    param()
    $sep = if ([Console]::OutputEncoding.WebName -match 'utf') { ' ' + [char]0x203A + ' ' } else { ' > ' }
    # The stack starts at Main menu when the menu opened it; a command (browse) starts it at its own screen.
    return (@('Main menu') + @($script:S.Nav | Where-Object { $_ -ne 'Main menu' })) -join $sep
}
function Show-AbsStatusBar {
    # One line: who is signed in, the subscription and the workspace, then the breadcrumb.
    [CmdletBinding()]
    param()
    $a = $script:S.Account
    $st = $script:S.Settings
    $parts = @(
        "Account $(if ($a) { $a.User } else { 'not signed in' })"
        "Subscription $(if ($a) { $a.SubscriptionName } else { '-' })"
        "Workspace $(if ($st -and $st.workspace.name) { $st.workspace.name } else { '-' })")
    $bar = ' ' + ($parts -join '  |  ') + ' '
    $w = Get-AbsWidth
    if ($bar.Length -gt $w) { $bar = $bar.Substring(0, [Math]::Max(10, $w - 1)) }
    [Console]::Out.WriteLine('')
    if ($script:S.Colour) { [Console]::Out.WriteLine(('{0}{1}{2}' -f "$([char]27)[7m", $bar.PadRight([Math]::Min($w, 140)), (Get-AbsColour 'off'))) }
    else { [Console]::Out.WriteLine($bar) }
    [Console]::Out.WriteLine(('{0}{1}{2}' -f (Get-AbsColour 'dim'), (Get-AbsBreadcrumb), (Get-AbsColour 'off')))
    Write-AbsLog "status: $bar | $(Get-AbsBreadcrumb)"
}
function Get-AbsNavFooter {
    [CmdletBinding()]
    [OutputType([string])]
    param([switch]$Root)
    $keys = @(if (-not $Root) { 'B Back'; 'M Main menu' }) + @('S Settings', 'W Save settings', '? Help', 'Q Quit', '/text Filter')
    return '  ' + ($keys -join '   ')
}
function Show-AbsScreen {
    # One screen: status bar, breadcrumb, title, the choices and the navigation keys. Returns the value picked, or __back__.
    # Main menu and Quit are thrown (New-AbsNav), so every screen between here and the main menu closes on the way.
    [CmdletBinding()]
    param([string]$Title, [object[]]$Choices, [string]$Help = '', [int]$Default = 1, [switch]$Root)
    $filter = ''
    while ($true) {
        Show-AbsStatusBar
        Write-AbsHeading $Title
        $shown = @($Choices | Where-Object { -not $filter -or $_.label -like "*$filter*" -or ([string]$_.value).StartsWith("__") })
        if ($filter) { Write-AbsInfo "Filter '$filter': $($shown.Count) of $($Choices.Count). Type / alone to clear it." }
        if ($script:S.Spectre -and -not $script:S.Input.Count) {
            $nav = @($script:NavLabels.Keys | Where-Object { -not $Root -or $_ -notin 'back', 'main' } | ForEach-Object { [pscustomobject]@{ value = "__$($_)__"; label = "($($script:NavLabels[$_]))" } })
            $all = @($shown) + $nav
            $labels = @($all | ForEach-Object { ConvertTo-AbsSearchLabel $_.label })
            $pick = Read-SpectreSelection -Message (Get-SpectreEscapedText "$Title  (type to search)") -Choices $labels -PageSize ([Math]::Max(8, [Math]::Min(20, [Console]::WindowHeight - 10))) -Color '#FF216B' -EnableSearch
            $v = $all[[array]::IndexOf($labels, $pick)].value
            Write-AbsLog "answer: $Title = $v"
            $act = if ($v -match '^__(back|main|settings|save|help|quit)__$') { $Matches[1] } else { '' }
        } else {
            $keys = @(for ($i = 0; $i -lt $shown.Count; $i++) { if ($shown[$i].PSObject.Properties['key'] -and $shown[$i].key) { [string]$shown[$i].key } else { [string]($i + 1) } })
            for ($i = 0; $i -lt $shown.Count; $i++) { [Console]::Out.WriteLine(('  {0,3}. {1}' -f $keys[$i], $shown[$i].label)) }
            [Console]::Out.WriteLine(('{0}{1}{2}' -f (Get-AbsColour 'dim'), (Get-AbsNavFooter -Root:$Root), (Get-AbsColour 'off')))
            $dk = if ($shown.Count -and $Default -ge 1 -and $Default -le $shown.Count) { $keys[$Default - 1] } else { '' }
            $a = (Read-AbsValue 'Choose' $dk).Trim()
            $act = ''
            if ($a -like '/*') { $filter = $a.Substring(1).Trim(); continue }
            $i = [array]::IndexOf([string[]]@($keys | ForEach-Object { $_.ToUpperInvariant() }), $a.ToUpperInvariant())
            if ($i -ge 0) { return $shown[$i].value }
            if ($script:NavKeys.Contains($a.ToUpperInvariant())) { $act = $script:NavKeys[$a.ToUpperInvariant()] }
            elseif ($a) {
                $m = @($shown | Where-Object { $_.label -like "*$a*" })
                if ($m.Count -eq 1) { return $m[0].value }
                Write-AbsFail "'$a' is not on this screen. Type a number or key from the list, /text to filter, or ? for help."; continue
            } else { continue }
            $v = $null
        }
        if (-not $act) { return $v }
        if ($Root -and $act -in 'back', 'main') { continue }
        switch ($act) {
            'back' { return '__back__' }
            'main' { throw (New-AbsNav 'main') }
            'quit' { throw (New-AbsNav 'quit') }
            'help' { Show-AbsHelpScreen -Title $Title -Help $Help }
            'save' { Save-AbsSettingsNow }
            'settings' {
                if (@($script:S.Nav) -contains 'Settings') { Write-AbsInfo 'You are in Settings.' }
                else { Show-AbsSettingsMenu }
            }
        }
    }
}
function Show-AbsHelpScreen {
    [CmdletBinding()]
    param([string]$Title, [string]$Help)
    Write-AbsHeading "Help: $Title"
    if ($Help) { Write-AbsInfo $Help }
    Write-AbsInfo 'Keys on every screen: B Back, M Main menu, S Settings, W Save settings, ? Help, Q Quit; /text filters the list and / alone clears the filter. A number or key picks a line.'
    Write-AbsInfo 'Every change is previewed (Azure what-if) and asks before it is made. Nothing secret is written to the settings file, the log or the reports.'
}
function Save-AbsSettingsNow {
    # W on any screen: the settings file, saved now (it holds no secret).
    [CmdletBinding()]
    param()
    if (-not $script:S.SettingsPath) { $script:S.SettingsPath = Read-AbsValue 'Save the settings to' './abstract-sentinel.settings.json' }
    try { Export-AbsSettings -Settings $script:S.Settings -Path $script:S.SettingsPath; Write-AbsOk "Saved $($script:S.SettingsPath) (no secrets)"; Add-AbsStep 'settings' 'file' 'save' 'changed' $script:S.SettingsPath }
    catch { Write-AbsFail $_.Exception.Message }
}

# ---------------------------------------------------------------------------------------------------------------------
# Rich output with a plain fallback: panels, tables, trees, a warning box, and a spinner around anything that waits.
# ---------------------------------------------------------------------------------------------------------------------
function Write-AbsPanel {
    [CmdletBinding()]
    param([string]$Title, [System.Collections.IDictionary]$Rows)
    $width = [Math]::Max(10, (@($Rows.Keys | ForEach-Object { "$_".Length }) | Measure-Object -Maximum).Maximum + 2)
    $lines = @($Rows.Keys | ForEach-Object { ('{0}{1}' -f "$_".PadRight($width), (Protect-AbsText ([string]$Rows[$_]))) })
    if ($script:S.Spectre) {
        try { Format-SpectrePanel -Data (Get-SpectreEscapedText ($lines -join "`n")) -Header (Get-SpectreEscapedText $Title) -Color '#FF216B' -Expand | Out-SpectreHost; Write-AbsLog "panel $Title"; return } catch { Write-AbsLog "panel fell back: $($_.Exception.Message)" }
    }
    Write-AbsHeading $Title
    foreach ($l in $lines) { Write-AbsOut "  $l" }
}
function Write-AbsTable {
    [CmdletBinding()]
    param([object[]]$Rows, [string[]]$Columns)
    if (-not $Rows.Count) { Write-AbsInfo '(none)'; return }
    $data = @($Rows | ForEach-Object { $r = $_; $h = [ordered]@{}; foreach ($c in $Columns) { $h[$c] = Protect-AbsText ([string]$r.$c) }; [pscustomobject]$h })
    foreach ($d in $data) { Write-AbsLog ("row " + (($Columns | ForEach-Object { "$_=$($d.$_)" }) -join '; ')) }
    if ($script:S.Spectre) {
        try { Format-SpectreTable -Data $data -Property $Columns -Color '#FF216B' -HeaderColor '#FF216B' -Wrap | Out-SpectreHost; return } catch { Write-AbsLog "table fell back: $($_.Exception.Message)" }
    }
    $w = Get-AbsWidth
    $widths = @{}
    foreach ($c in $Columns) { $widths[$c] = [Math]::Min(48, [Math]::Max($c.Length, (@($data | ForEach-Object { ([string]$_.$c).Length }) | Measure-Object -Maximum).Maximum)) }
    $total = ($widths.Values | Measure-Object -Sum).Sum + 2 * $Columns.Count
    if ($total -gt $w) { foreach ($d in $data) { foreach ($c in $Columns) { [Console]::Out.WriteLine(('  {0,-14} {1}' -f $c, $d.$c)) }; [Console]::Out.WriteLine('') }; return }
    [Console]::Out.WriteLine('  ' + (($Columns | ForEach-Object { $_.PadRight($widths[$_]) }) -join '  '))
    foreach ($d in $data) { [Console]::Out.WriteLine('  ' + (($Columns | ForEach-Object { $t = [string]$d.$_; if ($t.Length -gt $widths[$_]) { $t = $t.Substring(0, $widths[$_] - 1) + '~' }; $t.PadRight($widths[$_]) }) -join '  ')) }
}
function Write-AbsTree {
    [CmdletBinding()]
    param([string]$Root, [System.Collections.IDictionary]$Tree)
    if ($script:S.Spectre) {
        try {
            $data = @{ Value = (Get-SpectreEscapedText $Root); Children = @(foreach ($k in $Tree.Keys) { @{ Value = (Get-SpectreEscapedText "$k ($(@($Tree[$k]).Count))"); Children = @(foreach ($n in $Tree[$k]) { @{ Value = (Get-SpectreEscapedText $n) } }) } }) }
            Format-SpectreTree -Data $data -Color '#FF216B' | Out-SpectreHost; return
        } catch { Write-AbsLog "tree fell back: $($_.Exception.Message)" }
    }
    Write-AbsOut $Root
    $keys = @($Tree.Keys)
    for ($i = 0; $i -lt $keys.Count; $i++) {
        $last = $i -eq $keys.Count - 1
        Write-AbsOut ("  {0} {1} ({2})" -f $(if ($last) { '`--' } else { '|--' }), $keys[$i], @($Tree[$keys[$i]]).Count)
        foreach ($n in $Tree[$keys[$i]]) { Write-AbsOut ("  {0}    {1}" -f $(if ($last) { ' ' } else { '|' }), $n) }
    }
}
function Write-AbsWarnBox {
    [CmdletBinding()]
    param([string[]]$Lines)
    if ($script:S.Spectre) {
        try { Format-SpectrePanel -Data (Get-SpectreEscapedText ($Lines -join "`n")) -Header 'Warning' -Color '#f5c61e' -Expand | Out-SpectreHost; foreach ($l in $Lines) { Write-AbsLog "warning: $l" }; return } catch { Write-AbsLog "warn box fell back: $($_.Exception.Message)" }
    }
    foreach ($l in $Lines) { Write-AbsCheck $l }
}
function Invoke-AbsBusy {
    # A spinner with what is being done while Azure answers; plain text when there is no rich terminal.
    [CmdletBinding()]
    param([string]$Title, [scriptblock]$Script)
    Write-AbsTrace 'verbose' "busy: $Title"
    if ($script:S.Spectre) {
        $box = @{ v = $null }
        Invoke-SpectreCommandWithStatus -Title (Get-SpectreEscapedText $Title) -Spinner 'Dots' -Color '#FF216B' -ScriptBlock { $box.v = @(& $Script) } | Out-Null
        return $box.v
    }
    if (-not $script:S.NonInteractive) { [Console]::Out.WriteLine(('  {0}... {1}{2}' -f (Get-AbsColour 'dim'), $Title, (Get-AbsColour 'off'))) }
    return (& $Script)
}
