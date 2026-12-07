# Lab launcher: the module as built in this checkout, with the arguments given (no param block, so every --option reaches the tool).
# The lab's read-only group: the tool refuses to change it (the name stays out of the shipped module).
if (-not $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS) { $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS = 'abstract-sentinel-solution-lab' }
Import-Module (Join-Path $PSScriptRoot '../../../../templates/azure/_cli/abstract-sentinel/AbstractSentinel.psd1') -Force
exit (Invoke-AbstractSentinel -PassThru -Arguments $args)
