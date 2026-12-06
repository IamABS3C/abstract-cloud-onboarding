
# =====================================================================================================================
# U. Update: the manifest in the public repository names the latest version and the sha256 of every file. The tool
# checks it, downloads the new version beside the running one (never over it), verifies every file, and only then tells
# PowerShell to use it. New templates need no tool update: they are read from the same manifest each run.
# =====================================================================================================================
function Get-AbsModuleRoot {
    $first = ($env:PSModulePath -split [IO.Path]::PathSeparator | Where-Object { $_ -and $_ -like "$HOME*" } | Select-Object -First 1)
    if (-not $first) { $first = if ($IsWindows) { Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'PowerShell/Modules' } else { Join-Path $HOME '.local/share/powershell/Modules' } }
    return $first
}
function Test-AbsNewer([string]$Remote, [string]$Local) {
    try { return [version]$Remote -gt [version]$Local } catch { return $false }
}
function Get-AbsLatest {
    # The version the manifest at the base offers, or '' when it cannot be read (offline is not an error). The manifest nests
    # deeper than 5 levels: a shallow parse failed on every manifest, so no update was ever found (round 6, evidence 570).
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Base)
    try {
        if (Test-AbsIsUrl $Base) {
            $r = Invoke-WebRequest -Uri ($Base.TrimEnd('/') + '/_cli/abstract-sentinel/manifest.json') -UseBasicParsing -TimeoutSec 8 -ErrorAction Stop
            return [string](($r.Content | ConvertFrom-Json -Depth 100).version)
        }
        return [string]((Get-Content -LiteralPath (Join-Path $Base '_cli/abstract-sentinel/manifest.json') -Raw | ConvertFrom-Json -Depth 100).version)
    } catch { Write-AbsLog "update check: $($_.Exception.Message)"; return '' }
}
function Install-AbsSentinelVersion {
    # Download every file the manifest lists into a new version folder, verify each sha256, then publish the folder.
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Base, [object]$Manifest, [string]$Root = '')
    if (-not $Root) { $Root = Get-AbsModuleRoot }
    $dest = Join-Path (Join-Path $Root 'AbstractSentinel') $Manifest.version
    $stage = Join-Path ([IO.Path]::GetTempPath()) ('abstract-sentinel-' + [guid]::NewGuid().ToString('n'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    try {
        foreach ($f in $Manifest.files) {
            $to = Join-Path $stage $f.path
            if (Test-AbsIsUrl $Base) { Invoke-WebRequest -Uri ($Base.TrimEnd('/') + '/_cli/abstract-sentinel/' + $f.path) -OutFile $to -UseBasicParsing -ErrorAction Stop | Out-Null }
            else { Copy-Item -LiteralPath (Join-Path $Base "_cli/abstract-sentinel/$($f.path)") -Destination $to }
            $got = Get-AbsSha256 $to
            if ($got -ne $f.sha256) { throw "$($f.path) does not match the manifest (sha256 $got, expected $($f.sha256)). Nothing was installed." }
        }
        Set-Content -LiteralPath (Join-Path $stage 'install-source.txt') -Value $Base -Encoding utf8
        if (-not $PSCmdlet.ShouldProcess($dest, 'install abstract-sentinel')) { return '' }
        if (Test-Path -LiteralPath $dest) {
            $same = @($Manifest.files | Where-Object { -not (Test-Path -LiteralPath (Join-Path $dest $_.path)) -or (Get-AbsSha256 (Join-Path $dest $_.path)) -ne $_.sha256 }).Count -eq 0
            if ($same) { Copy-Item -LiteralPath (Join-Path $stage 'install-source.txt') -Destination $dest -Force; return $dest }
            $dest = "$dest-" + (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss')
        }
        New-Item -ItemType Directory -Path (Split-Path -Parent $dest) -Force | Out-Null
        Move-Item -LiteralPath $stage -Destination $dest
        return $dest
    } finally { if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue } }
}
function Get-AbsLatestRelease {
    # The newest abstract-sentinel release tag of the public repository (GitHub releases), or '' (offline is not an error).
    [CmdletBinding()]
    [OutputType([string])]
    param()
    try {
        $r = Invoke-RestMethod -Uri "https://api.github.com/repos/$($script:Release.Mirror)/releases?per_page=30" -Headers @{ 'User-Agent' = 'abstract-sentinel' } -TimeoutSec 8 -ErrorAction Stop
        $tags = @(@($r) | Where-Object { -not $_.draft -and -not $_.prerelease -and $_.tag_name -like 'abstract-sentinel-v*' } | ForEach-Object tag_name)
        return [string]($tags | Sort-Object { [version](($_ -replace '^abstract-sentinel-v', '') -replace '-.*$', '') } | Select-Object -Last 1)
    } catch { Write-AbsLog "releases not read: $($_.Exception.Message)"; return '' }
}
function Update-AbsSentinelTool {
    [CmdletBinding()]
    param([switch]$CheckOnly)
    Write-AbsHeading 'U. Update'
    $base = $script:S.ManifestSource
    # From a release, the update is the newest release tag: its files, checked against its own published checksum.
    if (Get-AbsBaseTag $base) {
        $tag = Get-AbsLatestRelease
        if ($tag) { $base = Get-AbsReleaseBase $tag }
    }
    $latest = Get-AbsLatest $base
    Write-AbsInfo "Running $script:AbsVersion. Templates and updates from $base."
    if (-not $latest) { Write-AbsCheck 'Could not read the manifest to check for an update.'; Add-AbsStep 'update' 'tool' 'status' 'warning' 'manifest not reachable'; return $false }
    if (-not (Test-AbsNewer $latest $script:AbsVersion)) { Write-AbsOk "abstract-sentinel $script:AbsVersion is the latest ($latest)."; Add-AbsStep 'update' 'tool' 'status' 'ok' "latest $latest"; return $true }
    Write-AbsCheck "Version $latest is available."
    if ($CheckOnly) { Add-AbsStep 'update' 'tool' 'status' 'warning' "update available $latest"; return $true }
    $m = Import-AbsManifest $base
    Show-AbsPlan @("Download abstract-sentinel $latest ($(@($m.files).Count) files), check every sha256 against the manifest", "Install  it beside $script:AbsVersion (the running version is not overwritten)")
    if (-not (Confirm-AbsChange "update abstract-sentinel to $latest")) { Add-AbsStep 'update' 'tool' 'install' 'skipped'; return $false }
    try { $dest = Install-AbsSentinelVersion -Base $base -Manifest $m }
    catch { Write-AbsFail $_.Exception.Message; Add-AbsStep 'update' 'tool' 'install' 'failed' $_.Exception.Message; return $false }
    Add-AbsStep 'update' 'tool' 'install' 'changed' "installed $latest in $dest"
    Write-AbsOk "Installed $latest in $dest. Start a new PowerShell, or run: Import-Module AbstractSentinel -RequiredVersion $latest -Force"
    return $true
}
