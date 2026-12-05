# Lab launcher: the module as built in this checkout, with the arguments given (no param block, so every --option reaches the tool).
Import-Module (Join-Path $PSScriptRoot '../../../../templates/azure/_cli/abstract-sentinel/AbstractSentinel.psd1') -Force
exit (Invoke-AbstractSentinel -PassThru -Arguments $args)
