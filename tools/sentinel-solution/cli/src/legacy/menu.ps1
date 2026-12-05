#Requires -Version 7.2
<#
.SYNOPSIS
    @@NAME@@: this menu is now abstract-sentinel, one tool for Bash and PowerShell (@@WHAT@@).

.DESCRIPTION
    Every parameter this script took still works. It installs abstract-sentinel for this user when it is not installed
    (each file checked against the sha256 in the published manifest), then hands every parameter over unchanged.
    The one-line start of the new tool: irm <public templates address>/_cli/abstract-sentinel/install.ps1 | iex
    Help for the new commands: abstract-sentinel help.

    @@GENERATED@@

.EXAMPLE
    ./@@NAME@@
#>
$ErrorActionPreference = 'Stop'
$base = if ($env:ABSTRACT_SENTINEL_BASE) { $env:ABSTRACT_SENTINEL_BASE } else { '' }
$i = [array]::IndexOf([string[]]@($args | ForEach-Object { "$_" }), '-TemplateBase')
if ($i -ge 0 -and $i + 1 -lt $args.Count) { $base = [string]$args[$i + 1] }
if (-not $base -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot '../../_cli/abstract-sentinel/manifest.json'))) { $base = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path }
if (-not $base) { $base = '@@RAWHOST@@' + '@@RAWPATH@@' }
if (-not (Get-Module -ListAvailable -Name AbstractSentinel)) {
    $env:ABSTRACT_SENTINEL_BASE = $base
    $env:ABSTRACT_SENTINEL_NO_START = '1'
    $src = if ($base -match '^https?://') { Invoke-RestMethod -Uri "$base/_cli/abstract-sentinel/install.ps1" } else { Get-Content -Raw -LiteralPath (Join-Path $base '_cli/abstract-sentinel/install.ps1') }
    & ([scriptblock]::Create($src))
    Remove-Item Env:ABSTRACT_SENTINEL_NO_START
}
Import-Module AbstractSentinel -ErrorAction Stop
exit (Invoke-AbstractSentinel -PassThru -LegacyMenu '@@MENU@@' -Arguments $args)
