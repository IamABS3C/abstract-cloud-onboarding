
# =====================================================================================================================
# R. Reports: every run writes a log, a JSON record and an HTML summary into the report folder. Every line passes through
# Protect-AbsText, so a secret the run touched cannot reach any of them.
# =====================================================================================================================
function Get-AbsReportDir {
    $d = if ($script:S.ReportDir) { $script:S.ReportDir } else { Join-Path (Get-Location) 'abstract-sentinel-reports' }
    if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
    return (Resolve-Path -LiteralPath $d).Path
}
function Start-AbsRunLog {
    [CmdletBinding(SupportsShouldProcess)]
    param()
    $stamp = $script:S.Started.ToString('yyyyMMddTHHmmssZ')
    $p = Join-Path (Get-AbsReportDir) "abstract-sentinel-$stamp.log"
    if (-not $PSCmdlet.ShouldProcess($p, 'create log')) { return }
    [void](New-AbsPrivateFile -Path $p)
    $script:S.LogPath = $p
    Write-AbsLog "start abstract-sentinel $script:AbsVersion engine=$($script:S.Engine) command=$($script:S.Command) base=$($script:S.ManifestSource)"
    if ($script:S.Transcript) {
        # The transcript is written to a private temporary file and copied into the report folder, redacted, at the end.
        # Created private (600) first, then appended to, so it is never readable by others, not even for a moment.
        $script:S.TranscriptPath = New-AbsPrivateFile -Path (Join-Path ([IO.Path]::GetTempPath()) ("abs-transcript-" + [guid]::NewGuid().ToString('n') + '.txt'))
        try { Start-Transcript -LiteralPath $script:S.TranscriptPath -Append -UseMinimalHeader -ErrorAction Stop | Out-Null } catch { Write-AbsLog "no transcript: $($_.Exception.Message)"; $script:S.TranscriptPath = '' }
    }
}
function ConvertTo-AbsHtml([AllowEmptyString()][string]$Text) { [System.Net.WebUtility]::HtmlEncode($Text) }
function Get-AbsSettingsView {
    if (-not $script:S.Settings) { return @{} }
    $copy = ($script:S.Settings | ConvertTo-Json -Depth 20 | ConvertFrom-Json -Depth 20)
    return $copy
}
function Complete-AbsRun {
    # Writes the JSON record and the HTML summary; returns their paths.
    [CmdletBinding(SupportsShouldProcess)]
    param()
    if (-not $script:S.LogPath) { return $null }
    $stamp = $script:S.Started.ToString('yyyyMMddTHHmmssZ')
    $dir = Split-Path -Parent $script:S.LogPath
    $a = $script:S.Account
    $rec = [ordered]@{
        tool = 'abstract-sentinel'; version = $script:AbsVersion; manifest = $(if ($script:S.Manifest) { $script:S.Manifest.version } else { '' }); templatesFrom = $script:S.ManifestSource
        engine = (Get-AbsEngineLabel); command = $script:S.Command; started = $script:S.Started.ToString('o'); ended = (Get-Date).ToUniversalTime().ToString('o')
        exitCode = $script:S.ExitCode; whatIf = $script:S.WhatIf
        account = $(if ($a) { [ordered]@{ user = $a.User; subscriptionId = $a.SubscriptionId; subscription = $a.SubscriptionName; tenantId = $a.TenantId } } else { $null })
        settings = (Get-AbsSettingsView); steps = @($script:S.Steps); created = @($script:S.Created); removed = @($script:S.Removed)
        log = (Split-Path -Leaf $script:S.LogPath)
    }
    if ($script:S.InMemory.ContainsKey('playbook-test')) { $rec['playbookTest'] = $script:S.InMemory['playbook-test'] }
    if ($script:S.InMemory.ContainsKey('diagnose')) { $rec['dataFlow'] = $script:S.InMemory['diagnose'] }
    if ($script:S.InMemory.ContainsKey('fallback-volume')) { $rec['fallbackVolume'] = $script:S.InMemory['fallback-volume'] }
    if ($script:S.InMemory.ContainsKey('versions')) { $rec['versions'] = $script:S.InMemory['versions'] }
    $rec['timeline'] = @($script:S.Timeline)
    $rec['operations'] = @($script:S.Operations)
    $rec['modulesInstalled'] = @($script:S.Installed)
    if ($script:S.TranscriptPath -and (Test-Path -LiteralPath $script:S.TranscriptPath)) {
        try { Stop-Transcript | Out-Null } catch { Write-AbsLog 'transcript already stopped' }
        $tp = New-AbsPrivateFile -Path (Join-Path $dir "abstract-sentinel-$stamp.transcript.txt")
        Set-Content -LiteralPath $tp -Value (Protect-AbsText (Get-Content -LiteralPath $script:S.TranscriptPath -Raw)) -Encoding utf8
        Remove-Item -LiteralPath $script:S.TranscriptPath -Force -ErrorAction SilentlyContinue
        if (-not $IsWindows) { & chmod 600 $tp }
        $rec['transcript'] = Split-Path -Leaf $tp
    }
    $jsonPath = Join-Path $dir "abstract-sentinel-$stamp.json"
    $htmlPath = Join-Path $dir "abstract-sentinel-$stamp.html"
    if (-not $PSCmdlet.ShouldProcess($jsonPath, 'write run record')) { return $null }
    foreach ($p in $jsonPath, $htmlPath) { [void](New-AbsPrivateFile -Path $p) }
    Set-Content -LiteralPath $jsonPath -Value (Protect-AbsText ($rec | ConvertTo-Json -Depth 30)) -Encoding utf8
    Set-Content -LiteralPath $htmlPath -Value (Protect-AbsText (Get-AbsHtmlReport $rec)) -Encoding utf8
    foreach ($p in $jsonPath, $htmlPath) { if (-not $IsWindows) { & chmod 600 $p } }
    Write-AbsLog "end exit=$($script:S.ExitCode) record=$jsonPath report=$htmlPath"
    return [pscustomobject]@{ Json = $jsonPath; Html = $htmlPath; Log = $script:S.LogPath }
}
# The official white lockup (brand/assets/abstract-logo-white.svg, unchanged), inlined by build_cli.py so the report needs no
# file beside it and no network.
$script:LogoWhite = @'
@@LOGOWHITE@@
'@
function Get-AbsHtmlReport {
    [CmdletBinding()]
    [OutputType([string])]
    param([System.Collections.IDictionary]$Record)
    $chip = @{ ok = '#0a8a5f'; changed = '#2e9bf0'; preview = '#6b7280'; skipped = '#6b7280'; warning = '#b7791f'; failed = '#C2004C' }
    $rows = foreach ($s in $Record.steps) {
        $c = $chip[$s.result]
        "<tr><td>$(ConvertTo-AbsHtml $s.time.Substring(11, 8))</td><td>$(ConvertTo-AbsHtml $s.section)</td><td><b>$(ConvertTo-AbsHtml $s.item)</b></td><td>$(ConvertTo-AbsHtml $s.action)</td><td><span class='chip' style='background:$c'>$(ConvertTo-AbsHtml $s.result)</span></td><td>$(ConvertTo-AbsHtml $s.detail)</td></tr>"
    }
    $made = foreach ($c in $Record.created) { "<tr><td>$(ConvertTo-AbsHtml $c.where)</td><td>$(ConvertTo-AbsHtml $c.kind)</td><td>$(ConvertTo-AbsHtml $c.name)</td><td class='id'>$(ConvertTo-AbsHtml $c.id)</td></tr>" }
    $gone = foreach ($c in $Record.removed) { "<tr><td>$(ConvertTo-AbsHtml $c.where)</td><td>$(ConvertTo-AbsHtml $c.kind)</td><td class='id'>$(ConvertTo-AbsHtml $c.id)</td></tr>" }
    $tl = @($Record.timeline)
    $tlRows = ''
    if ($tl.Count) {
        $max = [Math]::Max(1, (@($tl | ForEach-Object { [double]$_.seconds }) | Measure-Object -Maximum).Maximum)
        $tlRows = (@($tl | Sort-Object end | ForEach-Object {
                    $w = [Math]::Max(2, [int](100 * [double]$_.seconds / $max)); $c = if ($_.state -eq 'Succeeded') { '#01e69d' } else { '#C2004C' }
                    "<tr><td>$(ConvertTo-AbsHtml ([string]$_.end))</td><td>$(ConvertTo-AbsHtml $_.deployment)</td><td class='id'>$(ConvertTo-AbsHtml $_.resource)</td><td>$(ConvertTo-AbsHtml $_.state)</td><td><span class='bar' style='width:$($w)%;background:$c'></span> $('{0:N0}' -f [double]$_.seconds) s</td></tr>" }) -join "`n")
    }
    $opsRows = (@($Record.operations | Where-Object { $_.correlationId } | Select-Object -Last 60 | ForEach-Object { "<tr><td>$(ConvertTo-AbsHtml ([string]$_.time).Substring(11, 8))</td><td>$(ConvertTo-AbsHtml $_.method)</td><td>$($_.status)</td><td class='id'>$(ConvertTo-AbsHtml $_.path)</td><td class='id'>$(ConvertTo-AbsHtml $_.correlationId)</td></tr>" }) -join "`n")
    $failed = @($Record.steps | Where-Object result -EQ 'failed').Count
    $changed = @($Record.steps | Where-Object result -EQ 'changed').Count
    $verdict = if ($failed) { "$failed step(s) failed" } elseif ($Record.whatIf) { 'Preview: nothing changed' } elseif ($changed) { "$changed change(s) made" } else { 'Nothing changed' }
    $acct = if ($Record.account) { "$(ConvertTo-AbsHtml $Record.account.user) &middot; $(ConvertTo-AbsHtml $Record.account.subscription) ($(ConvertTo-AbsHtml $Record.account.subscriptionId))" } else { 'not signed in' }
    $set = $Record.settings
    $where = if ($set -and $set.resourceGroup) { "$(ConvertTo-AbsHtml $set.resourceGroup) &middot; workspace $(if ($set.workspace.name) { ConvertTo-AbsHtml $set.workspace.name } else { '-' })" } else { '-' }
    return @"
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>abstract-sentinel run $(ConvertTo-AbsHtml $Record.started)</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&family=Barlow+Semi+Condensed:wght@600;700&family=JetBrains+Mono&display=swap" rel="stylesheet">
<style>
:root{--pink:#FF216B;--mid:#E8005D;--deep:#C2004C;--ink:#060608;--bg:#ffffff;--soft:#f6f6f8;--line:#e6e6ea;--muted:#5b5b66}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 Barlow,system-ui,sans-serif}
header{background:var(--ink);color:#fff;padding:28px 32px;border-bottom:4px solid var(--pink)}
header{display:flex;flex-wrap:wrap;align-items:center;gap:14px 28px}header .logo{display:block;height:40px;width:auto;max-width:100%;flex:0 0 auto}
header .titles{flex:1 1 320px;min-width:0}header h1{overflow-wrap:anywhere}
@media (prefers-color-scheme:dark){:root{--bg:#0c0c10;--ink:#060608;--soft:#16161c;--line:#2a2a33;--muted:#a8a8b3}body{color:#ececf1}}
header h1{font:700 28px 'Barlow Semi Condensed',sans-serif;margin:6px 0 4px}header p{margin:0;color:#c9c9d1}
main{max-width:1180px;margin:0 auto;padding:24px 32px 48px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:0 0 24px}
.card{background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:14px 16px}.card b{display:block;font:700 22px 'Barlow Semi Condensed',sans-serif}
.card span{color:var(--muted);font-size:13px}h2{font:700 19px 'Barlow Semi Condensed',sans-serif;border-left:4px solid var(--pink);padding-left:10px;margin:28px 0 10px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.06em}.id{font:12px 'JetBrains Mono',monospace;word-break:break-all;color:var(--muted)}
.bar{display:inline-block;height:10px;border-radius:3px;vertical-align:middle}.chip{color:#fff;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600}footer{color:var(--muted);font-size:13px;margin-top:32px}
</style></head><body>
<header><span class="logo" role="img" aria-label="Abstract Security">$script:LogoWhite</span><div class="titles"><h1>Abstract Security for Microsoft Sentinel: run summary</h1>
<p>$(ConvertTo-AbsHtml $Record.command) &middot; $(ConvertTo-AbsHtml $Record.engine) &middot; abstract-sentinel $(ConvertTo-AbsHtml $Record.version)</p></div></header>
<main>
<div class="cards">
<div class="card"><b>$(ConvertTo-AbsHtml $verdict)</b><span>Result (exit code $($Record.exitCode))</span></div>
<div class="card"><b>$(@($Record.steps).Count)</b><span>Steps</span></div>
<div class="card"><b>$(@($Record.created).Count) / $(@($Record.removed).Count)</b><span>Created / removed</span></div>
<div class="card"><b style="font-size:15px">$where</b><span>Resource group</span></div>
</div>
<p><b>Signed in:</b> $acct<br><b>Started:</b> $(ConvertTo-AbsHtml $Record.started) &middot; <b>Ended:</b> $(ConvertTo-AbsHtml $Record.ended)<br><b>Templates from:</b> <span class="id">$(ConvertTo-AbsHtml $Record.templatesFrom)</span></p>
<h2>Steps</h2><table><tr><th>Time</th><th>Section</th><th>Item</th><th>Action</th><th>Result</th><th>Detail</th></tr>
$($rows -join "`n")</table>
<h2>Deployment timeline</h2>$(if ($tlRows) { "<table><tr><th>Finished</th><th>Deployment</th><th>Resource</th><th>State</th><th>Duration</th></tr>$tlRows</table>" } else { '<p>No deployment in this run.</p>' })
<h2>Created</h2>$(if ($made) { "<table><tr><th>Where</th><th>Kind</th><th>Name</th><th>Id</th></tr>$($made -join "`n")</table>" } else { '<p>Nothing.</p>' })
<h2>Removed</h2>$(if ($gone) { "<table><tr><th>Where</th><th>Kind</th><th>Id</th></tr>$($gone -join "`n")</table>" } else { '<p>Nothing.</p>' })
<h2>Azure operations and correlation ids</h2>$(if ($opsRows) { "<table><tr><th>Time</th><th>Call</th><th>Status</th><th>Path</th><th>Correlation id</th></tr>$opsRows</table>" } else { '<p>None recorded.</p>' })
<footer>The full log is $(ConvertTo-AbsHtml $Record.log), beside this file. No secret is written to this summary, the JSON record or the log.</footer>
</main></body></html>
"@
}
function Show-AbsReports {
    [CmdletBinding()]
    param()
    $d = Get-AbsReportDir
    $runs = @(Get-ChildItem -LiteralPath $d -Filter 'abstract-sentinel-*.json' | Where-Object Name -Match '^abstract-sentinel-\d{8}T\d{6}Z\.json$' | Sort-Object Name -Descending | Select-Object -First 15)
    Write-AbsHeading "R. Reports in $d"
    if (-not $runs) { Write-AbsInfo 'No runs recorded here yet.'; return }
    foreach ($r in $runs) {
        $j = Get-Content -LiteralPath $r.FullName -Raw | ConvertFrom-Json -Depth 30
        $f = @($j.steps | Where-Object result -EQ 'failed').Count
        $when = if ($j.started -is [datetime]) { $j.started.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss') } else { ([string]$j.started).Substring(0, 19) }
        Write-AbsOut ('  {0}  {1,-28} {2,-14} {3} steps{4}' -f $when, $j.command, $j.engine, @($j.steps).Count, $(if ($f) { ", $f failed" } else { '' }))
    }
    Write-AbsInfo "Open the .html file beside each record in a browser; the .log beside it holds every call (secrets removed)."
}

function Export-AbsDiagnosticBundle {
    # One zip for support: this folder's logs, records, reports and transcripts, the settings (they hold no secret), every
    # Azure call with its correlation id, and the operations of this tool's deployments and stacks in the resource group.
    [CmdletBinding(SupportsShouldProcess)]
    param()
    $dir = Get-AbsReportDir
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $work = New-AbsPrivateDir
    try {
        Get-ChildItem -LiteralPath $dir -File | Where-Object { $_.Name -like 'abstract-sentinel-*' -and $_.Extension -in '.log', '.json', '.html', '.txt' } | Copy-Item -Destination $work
        Set-Content -LiteralPath (Join-Path $work 'settings.json') -Value (Protect-AbsText ($script:S.Settings | ConvertTo-Json -Depth 20)) -Encoding utf8
        Set-Content -LiteralPath (Join-Path $work 'operations.json') -Value (Protect-AbsText (@($script:S.Operations) | ConvertTo-Json -Depth 5)) -Encoding utf8
        $deps = @()
        try {
            Connect-AbsAzure | Out-Null
            $list = Get-AbsArm "$(Get-AbsRgPath)/providers/Microsoft.Resources/deployments?api-version=2021-04-01"
            foreach ($d in @(@(Get-AbsList $list) | Where-Object { $_.name -like 'abstract-*' } | Select-Object -First 25)) {
                $ops = Get-AbsArm "$($d.id)/operations?api-version=2021-04-01"
                $deps += [pscustomobject]@{ name = $d.name; state = $d.properties.provisioningState; timestamp = $d.properties.timestamp; correlationId = $d.properties.correlationId
                    error = $(if ($d.properties.PSObject.Properties['error']) { $d.properties.error } else { $null })
                    operations = @(@(Get-AbsList $ops) | ForEach-Object { [pscustomobject]@{ state = $_.properties.provisioningState; resource = $(if ($_.properties.PSObject.Properties['targetResource'] -and $_.properties.targetResource) { $_.properties.targetResource.id } else { '' }); status = $_.properties.statusCode; message = $(if ($_.properties.PSObject.Properties['statusMessage']) { $_.properties.statusMessage } else { $null }); timestamp = $_.properties.timestamp; duration = $_.properties.duration } }) }
            }
            foreach ($n in 'abstract-sentinel-data', 'abstract-sentinel-content-stack') { $st = Get-AbsStack $n; if ($st) { $deps += [pscustomobject]@{ name = "stack $n"; state = $st.properties.provisioningState; resources = @($st.properties.resources).Count; deploymentId = $(if ($st.properties.PSObject.Properties['deploymentId']) { $st.properties.deploymentId } else { '' }) } } }
        } catch { Write-AbsLog "bundle: deployments not read: $($_.Exception.Message)" }
        Set-Content -LiteralPath (Join-Path $work 'deployments.json') -Value (Protect-AbsText ($deps | ConvertTo-Json -Depth 12)) -Encoding utf8
        $zip = Join-Path $dir "abstract-sentinel-diagnostics-$stamp.zip"
        if (-not $PSCmdlet.ShouldProcess($zip, 'write diagnostic bundle')) { return $null }
        # Zipped inside the private folder, made 600 there, then moved: never readable by others on its way.
        $tmpZip = Join-Path $work 'bundle.zip'
        Compress-Archive -Path (Join-Path $work '*') -DestinationPath $tmpZip -Force
        if (-not $IsWindows) { & chmod 600 $tmpZip }
        Move-Item -LiteralPath $tmpZip -Destination $zip -Force
        Write-AbsOk "Diagnostic bundle: $zip"
        if ($env:ACC_CLOUD -or $env:AZUREPS_HOST_ENVIRONMENT -like 'cloud-shell*') { Write-AbsInfo "In Cloud Shell, copy it to your computer with: download $zip" }
        Add-AbsStep 'diagnose' 'bundle' 'run' 'changed' $zip
        return $zip
    } finally { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}

function Clear-AbsTranscript {
    # A transcript still in the temporary folder (the run stopped before its record was written): stopped and deleted.
    [CmdletBinding()]
    param()
    if ($script:S -and $script:S.TranscriptPath -and (Test-Path -LiteralPath $script:S.TranscriptPath)) {
        try { Stop-Transcript | Out-Null } catch { Write-AbsLog 'transcript already stopped' }
        Remove-Item -LiteralPath $script:S.TranscriptPath -Force -ErrorAction SilentlyContinue
        $script:S.TranscriptPath = ''
    }
}
