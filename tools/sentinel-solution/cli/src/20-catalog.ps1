
# =====================================================================================================================
# The manifest: every file of the tool and every template it deploys, each with its sha256. Read from the folder the
# module was installed from (a checkout, or the public repository). A sha256 is an integrity check against a damaged or
# partial download, not a signature.
# =====================================================================================================================
function Get-AbsDefaultBase {
    [CmdletBinding()]
    [OutputType([string])]
    param()
    if ($env:ABSTRACT_SENTINEL_BASE) { return $env:ABSTRACT_SENTINEL_BASE.TrimEnd('/') }
    $src = Join-Path $PSScriptRoot 'install-source.txt'
    if (Test-Path -LiteralPath $src) { $b = (Get-Content -LiteralPath $src -Raw).Trim(); if ($b) { return $b.TrimEnd('/') } }
    $local = Join-Path $PSScriptRoot '../..'
    if (Test-Path -LiteralPath (Join-Path $local '_cli/abstract-sentinel/manifest.json')) { return (Resolve-Path -LiteralPath $local).Path }
    return 'https://raw.githubusercontent.com' + '/IamABS3C/abstract-cloud-templates/main/templates/azure'
}
function Test-AbsIsUrl([string]$Base) { return $Base -match '^https?://' }
function Get-AbsCacheDir {
    $d = if ($env:ABSTRACT_SENTINEL_HOME) { $env:ABSTRACT_SENTINEL_HOME } else { Join-Path $HOME '.abstract-sentinel' }
    $c = Join-Path $d 'cache'
    if (-not (Test-Path -LiteralPath $c)) { New-Item -ItemType Directory -Path $c -Force | Out-Null }
    return $c
}
function Get-AbsSha256 {
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Get-AbsRemoteFile {
    # A file below the base, as a local path. URLs are downloaded once into the cache. With -Sha256 the bytes must match.
    [CmdletBinding()]
    [OutputType([string])]
    param([string]$Base, [string]$RelativePath, [string]$Sha256 = '', [switch]$NoCache)
    if (Test-AbsIsUrl $Base) {
        $name = if ($Sha256) { "$Sha256-" + (Split-Path $RelativePath -Leaf) } else { [guid]::NewGuid().ToString('n') + '-' + (Split-Path $RelativePath -Leaf) }
        $dest = Join-Path (Get-AbsCacheDir) $name
        if ($NoCache -or -not $Sha256 -or -not (Test-Path -LiteralPath $dest)) {
            $uri = $Base.TrimEnd('/') + '/' + $RelativePath
            Write-AbsLog "download $uri"
            $tmp = "$dest.part"
            Invoke-WebRequest -Uri $uri -OutFile $tmp -UseBasicParsing -ErrorAction Stop | Out-Null
            Move-Item -LiteralPath $tmp -Destination $dest -Force
        }
    } else {
        $dest = Join-Path $Base $RelativePath
        if (-not (Test-Path -LiteralPath $dest)) { throw "$RelativePath is not in $Base." }
    }
    if ($Sha256) {
        $got = Get-AbsSha256 $dest
        if ($got -ne $Sha256.ToLowerInvariant()) {
            if (Test-AbsIsUrl $Base) { Remove-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue }
            throw "$RelativePath does not match the manifest (sha256 $got, expected $Sha256). The download is damaged or the file was changed; nothing was deployed."
        }
    }
    return $dest
}
function Import-AbsManifest {
    [CmdletBinding()]
    param([string]$Base)
    $f = Get-AbsRemoteFile -Base $Base -RelativePath '_cli/abstract-sentinel/manifest.json' -NoCache
    $m = Get-Content -LiteralPath $f -Raw | ConvertFrom-Json -Depth 100
    if (Test-AbsIsUrl $Base) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }
    if ($m.name -ne 'abstract-sentinel') { throw "The manifest at $Base is not the abstract-sentinel manifest." }
    $script:S.Manifest = $m
    $script:S.ManifestSource = $Base
    return $m
}

# ---------------------------------------------------------------------------------------------------------------------
# Items: every installable part, from the manifest
# ---------------------------------------------------------------------------------------------------------------------
$script:Sections = [ordered]@{
    setup = @{ key = '1'; label = 'Setup checks' }; settings = @{ key = '2'; label = 'Settings' }; identity = @{ key = '3'; label = 'Identity' }
    workspace = @{ key = '4'; label = 'Workspace' }; intake = @{ key = '5'; label = 'Data intake' }; content = @{ key = '6'; label = 'Content' }
    playbooks = @{ key = '7'; label = 'Playbooks' }; abstract = @{ key = '8'; label = 'Abstract' }; discovery = @{ key = '9'; label = 'Discovery' }
}
function Get-AbsItem {
    [CmdletBinding()]
    param([string]$Section = '', [string]$Id = '')
    $all = @($script:S.Manifest.items)
    if ($Id) { return $all | Where-Object id -EQ $Id | Select-Object -First 1 }
    if ($Section) { return @($all | Where-Object section -EQ $Section) }
    return $all
}
function Resolve-AbsItemList {
    # Item ids and aliases (rules, hunting, playbooks, vendors...) as item objects, in the order given. vendors and
    # families mean the ones in the settings.
    [CmdletBinding()]
    param([string[]]$Names)
    $out = [System.Collections.Generic.List[object]]::new()
    foreach ($n in @($Names | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })) {
        $hit = Get-AbsItem -Id $n
        if ($hit) { if (-not $out.Contains($hit)) { $out.Add($hit) }; continue }
        $group = @(Get-AbsItem | Where-Object { @($_.aliases) -contains $n })
        if ($n -eq 'vendors') { $want = @($script:S.Settings.intake.vendors); $group = @($group | Where-Object { $_.id -replace '^vendor-', '' -in $want }) }
        if ($n -eq 'families') { $want = @($script:S.Settings.intake.families); $group = @($group | Where-Object { $_.id -replace '^family-', '' -in $want }) }
        if ($n -in 'hub', 'content-hub') { $want = @($script:S.Settings.intake.vendors); $group = @($group | Where-Object { $_.id -replace '^hub-', '' -in $want }) }
        if (-not $group -and $n -notin 'vendors', 'families', 'hub', 'content-hub') { throw "Unknown item '$n'. List them: abstract-sentinel list items" }
        foreach ($g in $group) { if (-not $out.Contains($g)) { $out.Add($g) } }
    }
    return $out.ToArray()
}
function Get-AbsTemplateFile {
    [CmdletBinding()]
    [OutputType([string])]
    param([object]$Item)
    return (Get-AbsRemoteFile -Base $script:S.ManifestSource -RelativePath $Item.template -Sha256 $Item.sha256)
}
function Get-AbsTemplateHash {
    # Azure's own hash of a template, to compare with what a deployment ran (deployment properties.templateHash).
    [CmdletBinding()]
    [OutputType([string])]
    param([object]$Item)
    if ($script:S.HashCache.ContainsKey($Item.sha256)) { return $script:S.HashCache[$Item.sha256] }
    $f = Get-AbsTemplateFile $Item
    $r = Invoke-AbsRest -Method POST -Path '/providers/Microsoft.Resources/calculateTemplateHash?api-version=2021-04-01' -Body (Get-Content -LiteralPath $f -Raw)
    $h = if ($r.Status -eq 200) { [string]$r.Json.templateHash } else { '' }
    $script:S.HashCache[$Item.sha256] = $h
    return $h
}
