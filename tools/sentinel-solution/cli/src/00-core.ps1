
# =====================================================================================================================
# Abstract Security for Microsoft Sentinel: abstract-sentinel @@VERSION@@
# One module behind the menu and the command line. Every change is previewed (what-if) and confirmed; nothing secret is
# ever written to the settings file, the log, the JSON record or the HTML report.
# =====================================================================================================================

$script:AbsVersion = '@@VERSION@@'
$script:TagKey = '@@TAGKEY@@'
$script:TagValue = '@@TAGVALUE@@'
$script:Arm = 'https://management.azure.com'

# ---------------------------------------------------------------------------------------------------------------------
# Run state. Reset by Initialize-AbsRun at the start of every command or menu session.
# ---------------------------------------------------------------------------------------------------------------------
$script:S = $null
function New-AbsState {
    [CmdletBinding()]
    [OutputType([hashtable])]
    param()
    @{
        Engine = 'cli'; NonInteractive = $false; Yes = $false; WhatIf = $false; NoColor = $false; NoUpdateCheck = $false
        Base = ''; ReportDir = ''; SettingsPath = ''; Settings = $null; Manifest = $null; ManifestSource = ''
        Log = $null; LogPath = ''; Steps = [System.Collections.Generic.List[object]]::new()
        Created = [System.Collections.Generic.List[object]]::new(); Removed = [System.Collections.Generic.List[object]]::new()
        Secrets = [System.Collections.Generic.List[string]]::new(); Tokens = @{}; Account = $null; Started = (Get-Date).ToUniversalTime()
        Command = ''; Spectre = $false; Colour = $false; UpdateAvailable = ''; InMemory = @{}; TemplateCache = ''; HashCache = @{}
        ExitCode = 0
    }
}

# ---------------------------------------------------------------------------------------------------------------------
# Secrets: every secret value the run touches is registered, and every line of log, record and report passes through
# Protect-AbsText. A secret is held as a SecureString until the moment a request needs it.
# ---------------------------------------------------------------------------------------------------------------------
function Register-AbsSecret {
    [CmdletBinding()]
    param([AllowEmptyString()][AllowNull()][string]$Value)
    if (-not $script:S -or [string]::IsNullOrEmpty($Value) -or $Value.Length -lt 6) { return }
    $forms = @($Value, ($Value | ConvertTo-Json -Compress).Trim('"'), [uri]::EscapeDataString($Value), [System.Net.WebUtility]::UrlEncode($Value))
    foreach ($f in $forms) { if ($f -and -not $script:S.Secrets.Contains($f)) { $script:S.Secrets.Add($f) } }
}
function ConvertFrom-AbsSecure {
    [CmdletBinding()]
    [OutputType([string])]
    param([securestring]$Secure)
    if ($null -eq $Secure) { return '' }
    $plain = [System.Net.NetworkCredential]::new('', $Secure).Password
    Register-AbsSecret $plain
    return $plain
}
function ConvertTo-AbsSecure {
    [CmdletBinding()]
    [OutputType([securestring])]
    param([AllowEmptyString()][string]$Plain)
    Register-AbsSecret $Plain
    $s = [securestring]::new()
    foreach ($c in $Plain.ToCharArray()) { $s.AppendChar($c) }
    $s.MakeReadOnly()
    return $s
}
function Protect-AbsText {
    [CmdletBinding()]
    [OutputType([string])]
    param([AllowEmptyString()][AllowNull()][string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    $t = $Text
    if ($script:S) {
        foreach ($s in ($script:S.Secrets | Sort-Object Length -Descending)) { $t = $t.Replace($s, '***') }
    }
    # Shapes that are secrets whoever registered them: bearer tokens, JWTs, Key Vault secret values in a response.
    $t = [regex]::Replace($t, '(?i)(bearer\s+)[A-Za-z0-9\-\._~\+/=]{16,}', '$1***')
    $t = [regex]::Replace($t, 'eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}', '***')
    $t = [regex]::Replace($t, '(?i)("(?:value|client_secret|clientSecret|secretText|accessToken|access_token|api_key|apiKey|key)"\s*:\s*")[^"]{6,}(")', '$1***$2')
    return $t
}

# ---------------------------------------------------------------------------------------------------------------------
# Log, steps and created objects (the record every run writes; see 80-report.ps1)
# ---------------------------------------------------------------------------------------------------------------------
function Write-AbsLog {
    [CmdletBinding()]
    param([AllowEmptyString()][string]$Text)
    if (-not $script:S -or -not $script:S.LogPath) { return }
    $line = '{0} {1}' -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'), (Protect-AbsText $Text)
    Add-Content -LiteralPath $script:S.LogPath -Value $line -Encoding utf8
}
function Add-AbsStep {
    [CmdletBinding()]
    param([string]$Section, [string]$Item, [string]$Action, [ValidateSet('ok', 'changed', 'skipped', 'warning', 'failed', 'preview')][string]$Result, [string]$Detail = '')
    $step = [pscustomobject]@{ time = (Get-Date).ToUniversalTime().ToString('o'); section = $Section; item = $Item; action = $Action; result = $Result; detail = (Protect-AbsText $Detail) }
    $script:S.Steps.Add($step)
    if ($Result -eq 'failed') { $script:S.ExitCode = 1 }
    Write-AbsLog ("step {0}/{1} {2}: {3} {4}" -f $Section, $Item, $Action, $Result, $Detail)
}
function Add-AbsCreated {
    [CmdletBinding()]
    param([string]$Kind, [string]$Id, [string]$Name = '', [string]$Where = 'azure')
    $script:S.Created.Add([pscustomobject]@{ time = (Get-Date).ToUniversalTime().ToString('o'); where = $Where; kind = $Kind; id = $Id; name = $Name })
    Write-AbsLog "created $Where $Kind $Id $Name"
}
function Add-AbsRemoved {
    [CmdletBinding()]
    param([string]$Kind, [string]$Id, [string]$Where = 'azure')
    $script:S.Removed.Add([pscustomobject]@{ time = (Get-Date).ToUniversalTime().ToString('o'); where = $Where; kind = $Kind; id = $Id })
    Write-AbsLog "removed $Where $Kind $Id"
}

# ---------------------------------------------------------------------------------------------------------------------
# Output: PwshSpectreConsole when it is installed and this is a terminal, plain text otherwise. Colour is brand pink
# #FF216B for headings, teal for OK, amber for CHECK.
# ---------------------------------------------------------------------------------------------------------------------
function Initialize-AbsOutput {
    [CmdletBinding()]
    param()
    $tty = -not [Console]::IsOutputRedirected -and $env:TERM -ne 'dumb'
    $script:S.Colour = (-not $script:S.NoColor) -and (-not $env:NO_COLOR) -and $tty -and $Host.UI.SupportsVirtualTerminal
    $script:S.Spectre = $false
    if ($script:S.Colour -and -not $script:S.NonInteractive -and $PSVersionTable.PSVersion -ge [version]'7.4' -and -not $env:ABSTRACT_SENTINEL_PLAIN) {
        $pin = ($script:S.Manifest.pins.modules | Where-Object name -EQ 'PwshSpectreConsole').version
        $m = Get-Module -ListAvailable -Name PwshSpectreConsole | Where-Object { -not $pin -or $_.Version -eq [version]$pin } | Select-Object -First 1
        if ($m) {
            try { Import-Module $m.Path -ErrorAction Stop -WarningAction SilentlyContinue | Out-Null; $script:S.Spectre = $true }
            catch { Write-AbsLog "PwshSpectreConsole did not load: $($_.Exception.Message); plain menu" }
        }
    }
}
function Get-AbsColour([string]$Name) {
    if (-not $script:S -or -not $script:S.Colour) { return '' }
    $e = [char]27
    switch ($Name) {
        'pink' { "$e[38;2;255;33;107m" } 'white' { "$e[38;2;255;255;255m" } 'teal' { "$e[38;2;1;230;157m" } 'amber' { "$e[38;2;245;198;30m" } 'blue' { "$e[38;2;46;155;240m" }
        'bold' { "$e[1m" } 'dim' { "$e[2m" } 'off' { "$e[0m" } default { '' }
    }
}
function Write-AbsOut {
    [CmdletBinding()]
    param([AllowEmptyString()][string]$Text = '', [string]$Colour = '')
    $safe = Protect-AbsText $Text
    if ($Colour) { [Console]::Out.WriteLine(('{0}{1}{2}' -f (Get-AbsColour $Colour), $safe, (Get-AbsColour 'off'))) } else { [Console]::Out.WriteLine($safe) }
    Write-AbsLog "say: $Text"
}
function Write-AbsOk([string]$Text) { [Console]::Out.WriteLine(('  {0}OK{1}     {2}' -f (Get-AbsColour 'teal'), (Get-AbsColour 'off'), (Protect-AbsText $Text))); Write-AbsLog "ok: $Text" }
function Write-AbsCheck([string]$Text) { [Console]::Out.WriteLine(('  {0}CHECK{1}  {2}' -f (Get-AbsColour 'amber'), (Get-AbsColour 'off'), (Protect-AbsText $Text))); Write-AbsLog "check: $Text" }
function Write-AbsFail([string]$Text) { [Console]::Out.WriteLine(('  {0}ERROR{1}  {2}' -f (Get-AbsColour 'pink'), (Get-AbsColour 'off'), (Protect-AbsText $Text))); Write-AbsLog "error: $Text" }
function Write-AbsInfo([string]$Text) {
    $line = ''
    foreach ($w in ($Text -split '\s+')) {
        if (($line.Length + $w.Length) -gt 100) { [Console]::Out.WriteLine(('  {0}{1}{2}' -f (Get-AbsColour 'dim'), $line.TrimEnd(), (Get-AbsColour 'off'))); $line = '' }
        $line += "$w "
    }
    if ($line.Trim()) { [Console]::Out.WriteLine(('  {0}{1}{2}' -f (Get-AbsColour 'dim'), $line.TrimEnd(), (Get-AbsColour 'off'))) }
    Write-AbsLog "info: $Text"
}
function Write-AbsHeading([string]$Text) {
    [Console]::Out.WriteLine('')
    [Console]::Out.WriteLine(('{0}{1}{2}{3}' -f (Get-AbsColour 'pink'), (Get-AbsColour 'bold'), $Text, (Get-AbsColour 'off')))
    Write-AbsLog "== $Text"
}

# The banner: the official Abstract logo as ASCII art, generated at build time from banner/banner.json (build_cli.py writes
# the marker line below: each layout in 24-bit colour, in 256-colour and with no escape code). Layouts, by window width:
#   A  110 columns or wider: the full lockup (pink A and white wordmark), then the lines below it
#   B  the default: the A, about 36 columns, with the lines beside it
#   C  under 90 columns: a small A with the lines beside it
# Colour: 24-bit when the terminal is known to show it (Test-AbsTrueColour), brand pink from the 256-colour table when it is
# not, and none at all (the same art, no escape code, then the plain lines) with --no-color, NO_COLOR, no terminal or a dumb
# terminal.
@@BANNERART@@
function Test-AbsTrueColour {
    # 24-bit colour: COLORTERM says so, or a terminal known to draw it that does not set COLORTERM. Azure Cloud Shell does
    # not set COLORTERM (measured 2026-12-05: TERM xterm-256color, AZUREPS_HOST_ENVIRONMENT cloud-shell/1.0) and draws
    # 24-bit colour. ABSTRACT_SENTINEL_TRUECOLOR=1 or 0 overrides.
    [CmdletBinding()]
    [OutputType([bool])]
    param()
    if ($env:ABSTRACT_SENTINEL_TRUECOLOR -in '0', '1') { return $env:ABSTRACT_SENTINEL_TRUECOLOR -eq '1' }
    if ($env:COLORTERM -match '^(truecolor|24bit)$') { return $true }
    if ($env:AZUREPS_HOST_ENVIRONMENT -like 'cloud-shell*' -or $env:POWERSHELL_DISTRIBUTION_CHANNEL -eq 'CloudShell') { return $true }
    if ($env:WT_SESSION -or $env:TERM_PROGRAM -in 'vscode', 'iTerm.app', 'WezTerm') { return $true }
    return $false
}
function Get-AbsBannerLayout {
    [CmdletBinding()]
    [OutputType([string])]
    param([int]$Width = -1)
    if ($Width -lt 0) { $Width = try { [Console]::WindowWidth } catch { 0 } }
    if ($Width -le 0) { $Width = 100 }
    if ($Width -ge 110) { return 'A' }
    if ($Width -lt 90) { return 'C' }
    return 'B'
}
function Get-AbsBannerColour {
    [CmdletBinding()]
    [OutputType([string])]
    param()
    if (-not $script:S.Colour -or $env:TERM -eq 'dumb') { return 'none' }
    if (Test-AbsTrueColour) { return 'true' }
    return '256'
}
function Get-AbsHeaderLines {
    # The text of the header, as (label, value, colour) rows; the art layouts place them, the plain layout prints them.
    [CmdletBinding()]
    [OutputType([object[]])]
    param()
    $a = $script:S.Account
    $st = $script:S.Settings
    $rows = [Collections.Generic.List[object]]::new()
    $rows.Add(@('Signed in as', $(if ($a) { $a.User } else { 'not signed in' })))
    $rows.Add(@('Subscription', $(if ($a) { "$($a.SubscriptionName) ($($a.SubscriptionId))" } else { '' })))
    $rows.Add(@('Resource group', $(if ($st -and $st.resourceGroup) { $st.resourceGroup } else { '(not chosen)' })))
    $rows.Add(@('Workspace', $(if ($st -and $st.workspace.name) { $st.workspace.name } else { '(not chosen)' })))
    return , $rows.ToArray()
}
function Show-AbsHeader {
    [CmdletBinding()]
    param([int]$Width = -1)
    $layout = Get-AbsBannerLayout -Width $Width
    $mode = Get-AbsBannerColour
    $c = { param($n) if ($mode -eq 'none') { '' } else { Get-AbsColour $n } }
    $art = @($(switch ($mode) { 'true' { $script:BannerArt[$layout] } '256' { $script:BannerArt256[$layout] } default { $script:BannerArtPlain[$layout] } }))
    $version = "abstract-sentinel $($script:AbsVersion), engine $(Get-AbsEngineLabel)"
    $update = if ($script:S.UpdateAvailable) { "$([char]0x25CF) update available $($script:S.UpdateAvailable) (menu U)" } else { '' }
    $rows = Get-AbsHeaderLines
    if ($mode -eq 'none') {
        foreach ($row in $art) { [Console]::Out.WriteLine($row) }
        [Console]::Out.WriteLine('')
        [Console]::Out.WriteLine("Abstract Security for Microsoft Sentinel  $version")
        if ($update) { [Console]::Out.WriteLine("  Update available $($script:S.UpdateAvailable) (menu U)") }
        foreach ($r in $rows) { [Console]::Out.WriteLine(('  {0,-16} {1}' -f $r[0], (Protect-AbsText $r[1]))) }
        if ($script:S.LogPath) { [Console]::Out.WriteLine("  Log file         $($script:S.LogPath)") }
        return
    }
    $info = @($rows | ForEach-Object { '{0}{1,-15}{2} {3}' -f (& $c 'dim'), $_[0], (& $c 'off'), (Protect-AbsText $_[1]) })
    if ($layout -eq 'A') {
        foreach ($row in $art) { [Console]::Out.WriteLine($row) }
        [Console]::Out.WriteLine('')
        [Console]::Out.WriteLine(('{0}{1}Security for Microsoft Sentinel{2}   {3}{4}{2}{5}' -f (& $c 'pink'), (& $c 'bold'), (& $c 'off'), (& $c 'dim'), $version, $(if ($update) { '   ' + (& $c 'teal') + $update + (& $c 'off') } else { '' })))
        foreach ($l in $info) { [Console]::Out.WriteLine($l) }
    } else {
        $w = $script:BannerArtWidth[$layout]
        $side = if ($layout -eq 'B') {
            @('', ('{0}{1}abstract{2}' -f (& $c 'white'), (& $c 'bold'), (& $c 'off')), ('{0}{1}SECURITY FOR MICROSOFT SENTINEL{2}' -f (& $c 'pink'), (& $c 'bold'), (& $c 'off')), '',
              ('{0}{1}{2}' -f (& $c 'dim'), $version, (& $c 'off'))) + $(if ($update) { , ('{0}{1}{2}' -f (& $c 'teal'), $update, (& $c 'off')) } else { @() }) + @('') + $info
        } else {
            @(('{0}{1}abstract{2}  {3}Security for Microsoft Sentinel{2}' -f (& $c 'white'), (& $c 'bold'), (& $c 'off'), (& $c 'pink')),
              ('{0}{1}{2}' -f (& $c 'dim'), $version, (& $c 'off'))) + $(if ($update) { , ('{0}{1}{2}' -f (& $c 'teal'), $update, (& $c 'off')) } else { @() }) + $info
        }
        $n = [Math]::Max($art.Count, $side.Count)
        for ($i = 0; $i -lt $n; $i++) {
            $left = if ($i -lt $art.Count) { $art[$i] + (' ' * ($w - $script:BannerArtCols[$layout][$i])) } else { ' ' * $w }
            $right = if ($i -lt $side.Count) { $side[$i] } else { '' }
            [Console]::Out.WriteLine(($left + '   ' + $right).TrimEnd())
        }
    }
    if ($script:S.LogPath) { [Console]::Out.WriteLine(('{0}{1,-15}{2} {3}' -f (& $c 'dim'), 'Log file', (& $c 'off'), $script:S.LogPath)) }
}

# ---------------------------------------------------------------------------------------------------------------------
# Questions. Non-interactive runs take the default; a change without --yes stops with exit code 5.
# ---------------------------------------------------------------------------------------------------------------------
function Read-AbsValue {
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Question, [AllowEmptyString()][string]$Default = '', [string]$Pattern = '', [string]$Message = 'That value is not valid.')
    if ($script:S.NonInteractive) { return $Default }
    while ($true) {
        $a = if ($script:S.Spectre) { Read-SpectreText -Message (Get-SpectreEscapedText $Question) -DefaultAnswer $Default -AllowEmpty } else { Read-Host -Prompt ($(if ($Default) { "$Question [$Default]" } else { $Question })) }
        if (-not $a) { $a = $Default }
        if (-not $Pattern -or $a -match $Pattern) { Write-AbsLog "answer: $Question = $a"; return $a }
        Write-AbsFail "$Message Try again."
    }
}
function Read-AbsSecret {
    [CmdletBinding()]
    [OutputType([securestring])]
    param([string]$Question)
    if ($script:S.NonInteractive) { return $null }
    $s = Read-Host -Prompt "$Question (typing is hidden)" -AsSecureString
    Write-AbsLog "answer: $Question = (hidden)"
    if ($s -and $s.Length) { [void](ConvertFrom-AbsSecure $s) }
    return $s
}
function Read-AbsYesNo {
    [CmdletBinding()]
    [OutputType([bool])]
    param([string]$Question, [bool]$Default = $false)
    if ($script:S.NonInteractive) { return $Default }
    if ($script:S.Spectre) { $r = Read-SpectreConfirm -Message (Get-SpectreEscapedText $Question) -DefaultAnswer $(if ($Default) { 'y' } else { 'n' }); Write-AbsLog "answer: $Question = $r"; return [bool]$r }
    while ($true) {
        $a = (Read-Host -Prompt ("$Question [{0}]" -f $(if ($Default) { 'Y/n' } else { 'y/N' }))).Trim().ToLowerInvariant()
        if (-not $a) { $a = if ($Default) { 'y' } else { 'n' } }
        if ($a -in 'y', 'yes') { Write-AbsLog "answer: $Question = yes"; return $true }
        if ($a -in 'n', 'no') { Write-AbsLog "answer: $Question = no"; return $false }
        Write-AbsFail 'Answer y or n.'
    }
}
function Select-AbsOne {
    [CmdletBinding()]
    param([string]$Question, [object[]]$Choices, [int]$Default = 1)
    # Choices: objects with value and label
    if ($script:S.NonInteractive) { return $Choices[$Default - 1].value }
    if ($script:S.Spectre) {
        $labels = @($Choices | ForEach-Object { Get-SpectreEscapedText $_.label })
        $pick = Read-SpectreSelection -Message (Get-SpectreEscapedText $Question) -Choices $labels -PageSize 20 -Color '#FF216B'
        $i = [array]::IndexOf($labels, $pick)
        Write-AbsLog "answer: $Question = $($Choices[$i].value)"
        return $Choices[$i].value
    }
    # A choice can carry its own key (1-9, D, R, U, Q in the main menu); otherwise its position is its key.
    $keys = @(for ($i = 0; $i -lt $Choices.Count; $i++) { if ($Choices[$i].PSObject.Properties['key']) { [string]$Choices[$i].key } else { [string]($i + 1) } })
    for ($i = 0; $i -lt $Choices.Count; $i++) { [Console]::Out.WriteLine(('  {0,3}. {1}' -f $keys[$i], $Choices[$i].label)) }
    while ($true) {
        $a = (Read-AbsValue "$Question ($($keys[0])-$($keys[-1]))" $keys[$Default - 1]).Trim()
        $i = [array]::IndexOf([string[]]@($keys | ForEach-Object { $_.ToUpperInvariant() }), $a.ToUpperInvariant())
        if ($i -ge 0) { return $Choices[$i].value }
        Write-AbsFail "Type one of: $($keys -join ', ')."
    }
}
function Select-AbsMany {
    [CmdletBinding()]
    param([string]$Question, [object[]]$Choices, [string[]]$Default = @())
    $Default = @($Default | Where-Object { $_ })
    if ($script:S.NonInteractive) { return , @($Default) }
    $values = @($Choices | ForEach-Object { $_.value })
    if ($script:S.Spectre) {
        $labels = @($Choices | ForEach-Object { Get-SpectreEscapedText $_.label })
        $pick = @(Read-SpectreMultiSelection -Message (Get-SpectreEscapedText $Question) -Choices $labels -PageSize 20 -Color '#FF216B' -AllowEmpty)
        $sel = @($pick | ForEach-Object { $values[[array]::IndexOf($labels, $_)] })
        Write-AbsLog "answer: $Question = $($sel -join ',')"
        return , $sel
    }
    for ($i = 0; $i -lt $Choices.Count; $i++) { [Console]::Out.WriteLine(('  {0,3}. {1}' -f ($i + 1), $Choices[$i].label)) }
    Write-AbsInfo "Type numbers or names separated by commas, 'all', or 'none'."
    while ($true) {
        $a = Read-AbsValue $Question ($(if ($Default.Count) { $Default -join ',' } else { 'none' }))
        if ($a -eq 'none' -or -not $a) { return , @() }
        if ($a -eq 'all') { return , $values }
        $sel = @(); $bad = $false
        foreach ($x in ($a -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })) {
            if ($x -match '^[0-9]+$' -and [int]$x -ge 1 -and [int]$x -le $Choices.Count) { $x = $Choices[[int]$x - 1].value }
            if ($x -in $values) { $sel += $x } else { Write-AbsFail "'$x' is not in the list."; $bad = $true }
        }
        if (-not $bad) { return , $sel }
    }
}
# Every change passes through here after its preview. --what-if stops before it; --yes confirms it; a non-interactive run
# without --yes stops the whole command with exit code 5.
function Confirm-AbsChange {
    [CmdletBinding()]
    [OutputType([bool])]
    param([string]$What)
    if ($script:S.WhatIf) { Write-AbsCheck "Preview (--what-if): not changed: $What"; return $false }
    [Console]::Out.WriteLine('')
    Write-AbsOut ("About to change: {0}" -f $What) 'bold'
    if ($script:S.Yes) { Write-AbsLog 'confirmed by --yes'; return $true }
    if ($script:S.NonInteractive) { Write-AbsFail 'Stopped before the change: add --yes to allow it.'; $script:S.ExitCode = 5; throw [System.OperationCanceledException]::new('stopped before a change (no --yes)') }
    return (Read-AbsYesNo 'Go ahead' $false)
}
