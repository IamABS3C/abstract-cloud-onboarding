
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
        ExitCode = 0; LogLevel = 'normal'; TrueColor = $false; Width = 0; Banner = ''; Operations = [System.Collections.Generic.List[object]]::new()
        Installed = [System.Collections.Generic.List[object]]::new(); Nav = [System.Collections.Generic.List[string]]::new()
        Input = [System.Collections.Generic.Queue[string]]::new(); TranscriptPath = ''; Transcript = $false; PollSeconds = 0; Timeline = [System.Collections.Generic.List[object]]::new()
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
    $t = [regex]::Replace($t, '(?i)("(?:value|client_secret|clientSecret|secretText|accessToken|access_token|api_key|apiKey|key|key_value|keyValue)"\s*:\s*")[^"]{6,}(")', '$1***$2')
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
function Write-AbsTrace {
    # --verbose and --debug: what the tool is doing and, with --debug, every request and its correlation id. Always logged.
    [CmdletBinding()]
    param([ValidateSet('verbose', 'debug')][string]$Level, [string]$Text)
    Write-AbsLog "${Level}: $Text"
    if (-not $script:S) { return }
    $show = ($script:S.LogLevel -eq 'debug') -or ($script:S.LogLevel -eq 'verbose' -and $Level -eq 'verbose')
    if ($show) { [Console]::Error.WriteLine(('{0}[{1}] {2}{3}' -f (Get-AbsColour 'dim'), $Level, (Protect-AbsText $Text), (Get-AbsColour 'off'))) }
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
    # 24-bit colour where the terminal says so (COLORTERM), and in Azure Cloud Shell, Windows Terminal, VS Code and iTerm;
    # 256 colours otherwise.
    $script:S.TrueColor = $script:S.Colour -and (Test-AbsTrueColour)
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
function ConvertTo-Abs256([int]$R, [int]$G, [int]$B) {
    # The nearest colour of the xterm 6x6x6 cube (pink #FF216B is 197).
    $lv = { param($v) if ($v -lt 48) { 0 } elseif ($v -lt 115) { 1 } else { [int][Math]::Floor(($v - 35) / 40) } }
    return 16 + 36 * (& $lv $R) + 6 * (& $lv $G) + (& $lv $B)
}
function Get-AbsRgb([string]$Hex) {
    $h = $Hex.TrimStart('#')
    if (-not $script:S -or -not $script:S.Colour) { return '' }
    $r = [Convert]::ToInt32($h.Substring(0, 2), 16); $g = [Convert]::ToInt32($h.Substring(2, 2), 16); $b = [Convert]::ToInt32($h.Substring(4, 2), 16)
    if ($script:S.TrueColor) { return "$([char]27)[38;2;$r;$g;${b}m" }
    return "$([char]27)[38;5;$(ConvertTo-Abs256 $r $g $b)m"
}
function Get-AbsColour([string]$Name) {
    if (-not $script:S -or -not $script:S.Colour) { return '' }
    $e = [char]27
    switch ($Name) {
        'pink' { Get-AbsRgb 'FF216B' } 'teal' { Get-AbsRgb '01e69d' } 'amber' { Get-AbsRgb 'f5c61e' } 'blue' { Get-AbsRgb '2e9bf0' } 'white' { Get-AbsRgb 'FFFFFF' }
        'bold' { "$e[1m" } 'dim' { "$e[2m" } 'off' { "$e[0m" } default { '' }
    }
}
function Get-AbsWidth {
    if ($script:S -and $script:S.Width) { return [int]$script:S.Width }
    if ($env:COLUMNS -match '^\d+$' -and [int]$env:COLUMNS -gt 0) { return [int]$env:COLUMNS }
    try { $w = [Console]::WindowWidth; if ($w -gt 0) { return $w } } catch { Write-AbsLog 'no console width; 80' }
    return 80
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

# The banner: ASCII art of the official logo (build_cli.py draws it from the logo SVGs into the data below), each character
# in the logo's colour. Three layouts by width: compact under 90 columns (the mark, 16 columns, and one line), the mark (36
# columns) with the details beside it, and from 110 columns the full lockup (about 104 columns). With no colour the same
# art is printed without escape codes; without 24-bit colour, 256 colours (pink is 197).
$script:BannerData = @'
@@BANNERDATA@@
'@ | ConvertFrom-Json -Depth 10
function Get-AbsBannerLayout {
    [CmdletBinding()]
    [OutputType([string])]
    param([int]$Width = (Get-AbsWidth))
    if ($script:S -and $script:S.Banner -in 'compact', 'default', 'full') { return $script:S.Banner }
    if ($Width -lt 90) { return 'compact' }
    if ($Width -ge 110) { return 'full' }
    return 'default'
}
function Get-AbsBannerArt {
    # The art rows of one drawing (mark36, mark16 or lockup104), coloured when colour is on.
    [CmdletBinding()]
    [OutputType([string[]])]
    param([string]$Name)
    $lay = $script:BannerData.layouts.$Name
    $keys = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    $out = for ($i = 0; $i -lt $lay.text.Count; $i++) {
        $t = [string]$lay.text[$i]; $c = ([string]$lay.colour[$i]).PadRight($t.Length)
        if (-not ($script:S -and $script:S.Colour)) { $t; continue }
        $sb = [System.Text.StringBuilder]::new(); $prev = ' '
        for ($k = 0; $k -lt $t.Length; $k++) {
            $ck = $c[$k]
            if ($ck -ne ' ' -and $ck -ne $prev) { [void]$sb.Append((Get-AbsRgb $script:BannerData.palette[$keys.IndexOf($ck)])) }
            if ($ck -ne ' ') { $prev = $ck }
            [void]$sb.Append($t[$k])
        }
        [void]$sb.Append((Get-AbsColour 'off'))
        $sb.ToString()
    }
    return , @($out)
}
function Get-AbsBannerDetails {
    # The words beside or under the art: name, product line, version and update, account, workspace and subscription.
    [CmdletBinding()]
    [OutputType([string[]])]
    param()
    $a = $script:S.Account; $st = $script:S.Settings
    $dot = if ([Console]::OutputEncoding.WebName -match 'utf') { [string][char]0x25CF } else { '*' }
    $off = Get-AbsColour 'off'; $dim = Get-AbsColour 'dim'
    $upd = if ($script:S.UpdateAvailable) { "   $(Get-AbsColour 'teal')$dot update available $($script:S.UpdateAvailable)$off" } else { '' }
    $ws = if ($st -and $st.workspace.name) { $st.workspace.name } else { '(not chosen)' }
    return , @(
        "$(Get-AbsColour 'bold')$(Get-AbsColour 'white')abstract$off"
        "$(Get-AbsColour 'bold')$(Get-AbsColour 'pink')SECURITY FOR MICROSOFT SENTINEL$off"
        ''
        "${dim}Version$off       $script:AbsVersion, engine $(Get-AbsEngineLabel)$upd"
        "${dim}Account$off       $(if ($a) { $a.User } else { 'not signed in' })"
        "${dim}Workspace$off     $ws"
        "${dim}Subscription$off  $(if ($a) { $a.SubscriptionName } else { '-' })")
}
function Get-AbsBanner {
    # Every line of the banner for this width.
    [CmdletBinding()]
    [OutputType([string[]])]
    param([string]$Layout = (Get-AbsBannerLayout))
    $d = Get-AbsBannerDetails
    switch ($Layout) {
        'compact' {
            $a = $script:S.Account
            $line = "$(Get-AbsColour 'bold')$(Get-AbsColour 'white')abstract$(Get-AbsColour 'off') $(Get-AbsColour 'pink')SECURITY FOR MICROSOFT SENTINEL$(Get-AbsColour 'off') $script:AbsVersion"
            if ($script:S.UpdateAvailable) { $line += " $(Get-AbsColour 'teal')update $($script:S.UpdateAvailable)$(Get-AbsColour 'off')" }
            return , @((Get-AbsBannerArt 'mark16') + @($line, "$(Get-AbsColour 'dim')$(if ($a) { $a.User } else { 'not signed in' }) | $(if ($script:S.Settings.workspace.name) { $script:S.Settings.workspace.name } else { 'no workspace' })$(Get-AbsColour 'off')"))
        }
        'full' { return , @((Get-AbsBannerArt 'lockup104') + @('') + @($d | Select-Object -Skip 1 | Where-Object { $_ -ne '' })) }
        default {
            $art = Get-AbsBannerArt 'mark36'
            $plain = $script:BannerData.layouts.mark36.text
            $out = for ($i = 0; $i -lt [Math]::Max($art.Count, $d.Count + 3); $i++) {
                $pad = if ($i -lt $plain.Count) { ' ' * (36 - ([string]$plain[$i]).Length) } else { ' ' * 36 }
                $left = if ($i -lt $art.Count) { $art[$i] } else { '' }
                $right = if ($i -ge 3 -and ($i - 3) -lt $d.Count) { $d[$i - 3] } else { '' }
                ("$left$pad    $right").TrimEnd()
            }
            return , @($out)
        }
    }
}
function Show-AbsHeader {
    [CmdletBinding()]
    param()
    foreach ($row in (Get-AbsBanner)) { [Console]::Out.WriteLine($row) }
    if ($script:S.LogPath) { [Console]::Out.WriteLine(('{0}Log file   {1}{2}' -f (Get-AbsColour 'dim'), $script:S.LogPath, (Get-AbsColour 'off'))) }
    Write-AbsLog "banner $(Get-AbsBannerLayout) width $(Get-AbsWidth)"
}

function Test-AbsTrueColour {
    # 24-bit colour: COLORTERM says so, or a terminal known to draw it that does not set COLORTERM. Azure Cloud Shell does
    # not set COLORTERM (measured 2026-12-05: TERM xterm-256color, AZUREPS_HOST_ENVIRONMENT cloud-shell/1.0) and draws
    # 24-bit colour. ABSTRACT_SENTINEL_TRUECOLOR=1 or 0 overrides.
    [CmdletBinding()]
    [OutputType([bool])]
    param()
    if ($env:ABSTRACT_SENTINEL_TRUECOLOR -in '0', '1') { return $env:ABSTRACT_SENTINEL_TRUECOLOR -eq '1' }
    if ($env:COLORTERM -match '^(truecolor|24bit)$') { return $true }
    if ($env:AZUREPS_HOST_ENVIRONMENT -like 'cloud-shell*' -or $env:POWERSHELL_DISTRIBUTION_CHANNEL -eq 'CloudShell' -or $env:ACC_CLOUD) { return $true }
    if ($env:WT_SESSION -or $env:TERM_PROGRAM -in 'vscode', 'iTerm.app', 'WezTerm') { return $true }
    return $false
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
        $a = if ($script:S.Input.Count) {
            # Scripted answers (tests, and a run driven by --input-file): taken in order, shown as if typed.
            $x = $script:S.Input.Dequeue(); [Console]::Out.WriteLine("$Question$(if ($Default) { " [$Default]" }): $x"); $x
        } elseif ($script:S.Spectre) { Assert-AbsCanPrompt $Question; Read-SpectreText -Message (Get-SpectreEscapedText $Question) -DefaultAnswer $Default -AllowEmpty } else { Assert-AbsCanPrompt $Question; Read-Host -Prompt ($(if ($Default) { "$Question [$Default]" } else { $Question })) }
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
    Assert-AbsCanPrompt $Question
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
    if ($script:S.Spectre -and -not $script:S.Input.Count) { $r = Read-SpectreConfirm -Message (Get-SpectreEscapedText $Question) -DefaultAnswer $(if ($Default) { 'y' } else { 'n' }); Write-AbsLog "answer: $Question = $r"; return [bool]$r }
    while ($true) {
        $q = '{0} [{1}]' -f $Question, $(if ($Default) { 'Y/n' } else { 'y/N' })
        $a = $(if ($script:S.Input.Count) { $x = $script:S.Input.Dequeue(); [Console]::Out.WriteLine("${q}: $x"); $x } else { Assert-AbsCanPrompt $Question; Read-Host -Prompt $q }).Trim().ToLowerInvariant()
        if (-not $a) { $a = if ($Default) { 'y' } else { 'n' } }
        if ($a -in 'y', 'yes') { Write-AbsLog "answer: $Question = yes"; return $true }
        if ($a -in 'n', 'no') { Write-AbsLog "answer: $Question = no"; return $false }
        Write-AbsFail 'Answer y or n.'
    }
}
function ConvertTo-AbsSearchLabel {
    # Spectre's search highlight (StringExtensions.Highlight) unescapes [[ to [ before it re-parses the label as markup,
    # so any label carrying a bracket throws "malformed markup tag" as soon as a letter is typed. A searchable list
    # therefore shows brackets as parentheses; the pick is mapped back by position, never by label text.
    param([string]$Label)
    Get-SpectreEscapedText ($Label.Replace('[', '(').Replace(']', ')'))
}
function Select-AbsOne {
    [CmdletBinding()]
    param([string]$Question, [object[]]$Choices, [int]$Default = 1, [string]$BackValue = '')
    # Choices: objects with value and label. B Back answers BackValue (or the default, which changes nothing) and M Main
    # menu leaves for the main menu, as on every other screen; a choice with its own key B or M keeps that key.
    if ($script:S.NonInteractive) { return $Choices[$Default - 1].value }
    $back = if ($BackValue) { $BackValue } else { $Choices[$Default - 1].value }
    if ($script:S.Spectre -and -not $script:S.Input.Count) {
        Assert-AbsCanPrompt $Question
        $labels = @($Choices | ForEach-Object { ConvertTo-AbsSearchLabel $_.label }) + @('(Back)', '(Main menu)')
        $pick = Read-SpectreSelection -Message (Get-SpectreEscapedText $Question) -Choices $labels -PageSize 20 -Color '#FF216B' -EnableSearch
        $i = [array]::IndexOf($labels, $pick)
        if ($i -eq $labels.Count - 2) { return $back }
        if ($i -eq $labels.Count - 1) { throw (New-AbsNav 'main') }
        Write-AbsLog "answer: $Question = $($Choices[$i].value)"
        return $Choices[$i].value
    }
    # A choice can carry its own key (1-9, D, R, U, Q in the main menu); otherwise its position is its key.
    $keys = @(for ($i = 0; $i -lt $Choices.Count; $i++) { if ($Choices[$i].PSObject.Properties['key']) { [string]$Choices[$i].key } else { [string]($i + 1) } })
    for ($i = 0; $i -lt $Choices.Count; $i++) { [Console]::Out.WriteLine(('  {0,3}. {1}' -f $keys[$i], $Choices[$i].label)) }
    $navOwn = @($keys | ForEach-Object { $_.ToUpperInvariant() })
    $navLine = @(@('B Back', 'M Main menu') | Where-Object { $_.Substring(0, 1) -notin $navOwn })
    if ($navLine) { [Console]::Out.WriteLine('  ' + ($navLine -join '    ')) }
    while ($true) {
        $a = (Read-AbsValue "$Question ($($keys[0])-$($keys[-1]))" $keys[$Default - 1]).Trim()
        $i = [array]::IndexOf([string[]]$navOwn, $a.ToUpperInvariant())
        if ($i -ge 0) { return $Choices[$i].value }
        if ($a -ieq 'B') { return $back }
        if ($a -ieq 'M') { throw (New-AbsNav 'main') }
        Write-AbsFail "Type one of: $($keys -join ', ')."
    }
}
function Select-AbsMany {
    [CmdletBinding()]
    param([string]$Question, [object[]]$Choices, [string[]]$Default = @())
    $Default = @($Default | Where-Object { $_ })
    if ($script:S.NonInteractive) { return , @($Default) }
    $values = @($Choices | ForEach-Object { $_.value })
    if ($script:S.Spectre -and -not $script:S.Input.Count) {
        $labels = @($Choices | ForEach-Object { Get-SpectreEscapedText $_.label })
        $navs = @('[[Back: no change]]', '[[Main menu]]')
        $pick = @(Read-SpectreMultiSelection -Message (Get-SpectreEscapedText $Question) -Choices (@($labels) + $navs) -PageSize 20 -Color '#FF216B' -AllowEmpty)
        if ($pick | Where-Object { $_ -in '[[Main menu]]', '[Main menu]' }) { throw (New-AbsNav 'main') }
        if ($pick | Where-Object { $_ -in '[[Back: no change]]', '[Back: no change]' }) { return , @($Default) }
        $sel = @($pick | ForEach-Object { $values[[array]::IndexOf($labels, $_)] })
        Write-AbsLog "answer: $Question = $($sel -join ',')"
        return , $sel
    }
    for ($i = 0; $i -lt $Choices.Count; $i++) { [Console]::Out.WriteLine(('  {0,3}. {1}' -f ($i + 1), $Choices[$i].label)) }
    Write-AbsInfo "Type numbers or names separated by commas, 'all', or 'none'; /text lists the lines that match."
    [Console]::Out.WriteLine('  B Back (no change)    M Main menu')
    while ($true) {
        $a = Read-AbsValue $Question ($(if ($Default.Count) { $Default -join ',' } else { 'none' }))
        # B and M are navigation unless a value is spelled exactly that way (a value 'b' is still picked by typing b).
        if ($a -ieq 'B' -and $a -cnotin $values) { return , @($Default) }
        if ($a -ieq 'M' -and $a -cnotin $values) { throw (New-AbsNav 'main') }
        if ($a -like '/*') {
            $f = $a.Substring(1).Trim()
            for ($i = 0; $i -lt $Choices.Count; $i++) { if ($Choices[$i].label -like "*$f*") { [Console]::Out.WriteLine(('  {0,3}. {1}' -f ($i + 1), $Choices[$i].label)) } }
            continue
        }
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

function Get-AbsList {
    # The items of an ARM list answer ({ value: [...] }), and none when the answer is missing or an error object: under
    # Set-StrictMode 3, $null.value and a missing value property both throw.
    [CmdletBinding()]
    param([AllowNull()][object]$Object)
    if ($null -eq $Object) { return }
    if ($Object -is [System.Collections.IDictionary]) { if ($Object.Contains('value') -and $null -ne $Object['value']) { return $Object['value'] }; return }
    $p = $Object.PSObject.Properties['value']
    if ($p -and $null -ne $p.Value) { return $p.Value }
}

function Test-AbsNoTerminal {
    # No terminal to answer from: input redirected or closed, and no scripted answers left.
    [OutputType([bool])]
    param()
    return ([Console]::IsInputRedirected -and -not $script:S.Input.Count)
}
function Assert-AbsCanPrompt([string]$Question) {
    # Read-Host on a closed or redirected input ends PowerShell at once with exit code 0, without a finally block or a run
    # record (measured on 7.6). So a question with no terminal to answer it stops the run here, in words, with exit code 2.
    # The error is marked: a menu that reports an error and asks again would otherwise ask for ever (a 22 MB log was measured).
    if (Test-AbsNoTerminal) {
        $e = [System.ArgumentException]::new("abstract-sentinel needs an answer to '$Question', and its input is not a terminal. Run it in a terminal, or give the answer as a flag or setting and add --non-interactive.")
        $e.Data['abs-no-terminal'] = $true
        throw $e
    }
}
function Test-AbsNoTerminalError([object]$ErrorRecord) {
    # True for the no-terminal stop above, which every menu passes on instead of asking again.
    $x = if ($ErrorRecord -is [System.Management.Automation.ErrorRecord]) { $ErrorRecord.Exception } else { $ErrorRecord }
    while ($x) { if ($x.Data -and $x.Data['abs-no-terminal']) { return $true }; $x = $x.InnerException }
    return $false
}
