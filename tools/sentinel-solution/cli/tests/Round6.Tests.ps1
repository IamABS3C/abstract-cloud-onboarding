#Requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '5.5.0' }
# Round 6: the fallback table choice, the banner, and navigation on every screen. Nothing here reaches Azure.
#   pwsh -NoProfile -c "Invoke-Pester tools/sentinel-solution/cli/tests"

BeforeAll {
    $script:Repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
    $script:Base = Join-Path $script:Repo 'templates/azure'
    Import-Module (Join-Path $script:Base '_cli/abstract-sentinel/AbstractSentinel.psd1') -Force
    $env:NO_COLOR = '1'
    function script:New-TestState {
        InModuleScope AbstractSentinel -Parameters @{ Base = $script:Base } {
            param($Base)
            $script:S = New-AbsState
            [void](Import-AbsManifest $Base)
            $script:S.Settings = New-AbsSettings
            $script:S.Account = [pscustomobject]@{ User = 'lab@example.com'; SubscriptionId = '00000000-0000-0000-0000-000000000000'; SubscriptionName = 'Lab'; TenantId = 't' }
        }
    }
}

Describe 'fallback table: the choice, the warning for off, and backward compatibility' {
    BeforeEach { New-TestState }
    It 'a new settings file defaults to whenNeeded and sends it with store-once on' {
        InModuleScope AbstractSentinel {
            $P = ConvertTo-AbsSolutionParameters -Settings $script:S.Settings
            $P.fallbackTable | Should -Be 'whenNeeded'
            $P.excludeAsimFromAbstractTable | Should -BeTrue
        }
    }
    It 'a settings file from before the choice keeps its behaviour: no fallbackTable is sent (store-once off stays always)' {
        InModuleScope AbstractSentinel {
            $p = Join-Path ([IO.Path]::GetTempPath()) "abs-fb-$([guid]::NewGuid().ToString('n')).json"
            '{"resourceGroup":"rg1","intake":{"vendors":["okta"]}}' | Set-Content -LiteralPath $p
            $s = Import-AbsSettings $p
            $s.intake.fallbackTable | Should -Be ''
            Get-AbsEffectiveFallback $s | Should -Be 'always'
            $P = ConvertTo-AbsSolutionParameters -Settings $s
            $P.ContainsKey('fallbackTable') | Should -BeFalse
            $P.excludeAsimFromAbstractTable | Should -BeFalse
            '{"intake":{"storeOnce":true}}' | Set-Content -LiteralPath $p
            Get-AbsEffectiveFallback (Import-AbsSettings $p) | Should -Be 'whenNeeded'
            Remove-Item -LiteralPath $p
        }
    }
    It 'an ARM parameters file without fallbackTable imports as empty, so the redeploy is unchanged' {
        InModuleScope AbstractSentinel {
            $p = Join-Path ([IO.Path]::GetTempPath()) "abs-fbp-$([guid]::NewGuid().ToString('n')).json"
            '{"parameters":{"excludeAsimFromAbstractTable":{"value":false}}}' | Set-Content -LiteralPath $p
            $r = Import-AbsArmParameters -Settings $script:S.Settings -Path $p
            $r.Settings.intake.fallbackTable | Should -Be ''
            (ConvertTo-AbsSolutionParameters -Settings $r.Settings).ContainsKey('fallbackTable') | Should -BeFalse
            Remove-Item -LiteralPath $p
        }
    }
    It '--fallback-table sets the value, --store-once means whenNeeded, and a wrong value is refused' {
        InModuleScope AbstractSentinel {
            Set-AbsFromFlags -Flags @{ 'fallback-table' = 'off' } -Params @()
            $script:S.Settings.intake.fallbackTable | Should -Be 'off'
            Set-AbsFromFlags -Flags @{ 'store-once' = $true } -Params @()
            $script:S.Settings.intake.fallbackTable | Should -Be 'whenNeeded'
            { Set-AbsFromFlags -Flags @{ 'fallback-table' = 'sometimes' } -Params @() } | Should -Throw '*whenNeeded, always or off*'
        }
    }
    It 'off warns plainly and names the selected sources it affects' {
        InModuleScope AbstractSentinel {
            $s = $script:S.Settings
            $s.intake.vendors = @('okta', 'aws-cloudtrail'); $s.intake.fallbackTable = 'off'
            $w = (Get-AbsFallbackWarning $s) -join "`n"
            $w | Should -Match 'will not be stored'
            $w | Should -Match 'Okta: Okta records that are not System Log events'
            $w | Should -Match 'AWS CloudTrail'
            $w | Should -Match 'Every other source you send'
            $w | Should -Not -Match 'Cisco Umbrella'
            $s.intake.fallbackTable = 'whenNeeded'
            @(Get-AbsFallbackWarning $s).Count | Should -Be 0
        }
    }
    It 'off with nothing else on the main rule is refused before Azure refuses it' {
        InModuleScope AbstractSentinel {
            $s = $script:S.Settings; $s.intake.fallbackTable = 'off'; $s.intake.vendors = @(); $s.intake.asim = @()
            Test-AbsFallbackStores $s | Should -Match 'nothing would be stored'
            $s.intake.vendors = @('okta')
            Test-AbsFallbackStores $s | Should -Be ''
        }
    }
    It 'shows where events go under each choice' {
        InModuleScope AbstractSentinel {
            $s = $script:S.Settings; $s.intake.vendors = @('okta')
            foreach ($m in 'whenNeeded', 'always', 'off') {
                $s.intake.fallbackTable = $m
                $rows = Get-AbsRouting $s
                ($rows | Where-Object source -EQ 'Okta').goesTo | Should -Be 'OktaV2_CL'
                $other = $rows | Where-Object source -EQ 'Every other source you send'
                if ($m -eq 'off') { $other.goesTo | Should -Be '(none)' } else { $other.goesTo | Should -Be 'AbstractEventLogs_CL' }
            }
        }
    }
    It 'prints the routing table and, for off, the warning box, in every mode (no workspace: volume not measurable)' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsWorkspace { $null }
            $s = $script:S.Settings; $s.intake.vendors = @('okta')
            foreach ($m in 'whenNeeded', 'always', 'off') {
                $s.intake.fallbackTable = $m
                $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
                try { Show-AbsRouting -Settings $s -Measure } finally { [Console]::SetOut($old) }
                $o = $sw.ToString()
                $o | Should -Match 'Where events go'
                $o | Should -Match 'not measurable yet'
                if ($m -eq 'off') { $o | Should -Match 'will not be stored' } else { $o | Should -Not -Match 'will not be stored' }
            }
        }
    }
    It 'a rule piece gets the fallback table from the settings' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsWorkspaceRegion { 'eastus' }
            $script:S.Settings.workspace.name = 'ws'; $script:S.Settings.intake.fallbackTable = 'always'
            (Get-AbsItemParameters (Get-AbsItem -Id 'vendor-okta')).fallbackTable | Should -Be 'always'
        }
    }
}

Describe 'banner' {
    BeforeEach { New-TestState }
    It 'prints the same art with no escape codes when there is no colour, in every layout' {
        InModuleScope AbstractSentinel {
            $script:S.Colour = $false
            foreach ($l in 'compact', 'default', 'full') {
                $out = (Get-AbsBanner -Layout $l) -join "`n"
                $out | Should -Not -Match ([regex]::Escape([string][char]27))
                $out | Should -Match '#'
            }
        }
    }
    It 'fits the widths: compact under 90 columns, the mark at 36, the lockup at 110' {
        InModuleScope AbstractSentinel {
            $script:S.Colour = $false
            (@(Get-AbsBanner -Layout 'compact') | ForEach-Object { $_.Length } | Measure-Object -Maximum).Maximum | Should -BeLessOrEqual 89
            $script:BannerData.layouts.mark16.width | Should -BeLessOrEqual 16
            $script:BannerData.layouts.mark36.width | Should -Be 36
            (@(Get-AbsBanner -Layout 'default') | ForEach-Object { $_.Length } | Measure-Object -Maximum).Maximum | Should -BeLessOrEqual 109
            (@(Get-AbsBanner -Layout 'full') | ForEach-Object { $_.Length } | Measure-Object -Maximum).Maximum | Should -BeLessOrEqual 110
            Get-AbsBannerLayout -Width 80 | Should -Be 'compact'
            Get-AbsBannerLayout -Width 100 | Should -Be 'default'
            Get-AbsBannerLayout -Width 120 | Should -Be 'full'
        }
    }
    It 'uses the logo colours: 24-bit pink with truecolor, 256-colour 197 without it' {
        InModuleScope AbstractSentinel {
            $script:S.Colour = $true; $script:S.TrueColor = $true
            (Get-AbsBannerArt 'mark36') -join '' | Should -Match ([regex]::Escape("$([char]27)[38;2;255;33;107m"))
            $script:S.TrueColor = $false
            $art = (Get-AbsBannerArt 'mark36') -join ''
            $art | Should -Match ([regex]::Escape("$([char]27)[38;5;197m"))
            $art | Should -Not -Match '38;2;'
            @($script:BannerData.palette) | Should -Be @('FF216B', 'E8005D', 'C2004C', 'FFFFFF')
        }
    }
    It 'shows the details: abstract, the product line, version, update, account, workspace and subscription' {
        InModuleScope AbstractSentinel {
            $script:S.Colour = $false; $script:S.UpdateAvailable = '9.9.9'; $script:S.Settings.workspace.name = 'law-lab'
            $t = (Get-AbsBanner -Layout 'default') -join "`n"
            foreach ($w in 'abstract', 'SECURITY FOR MICROSOFT SENTINEL', 'update available 9.9.9', 'lab@example.com', 'law-lab', 'Lab') { $t | Should -Match ([regex]::Escape($w)) }
        }
    }
}

Describe 'navigation: every screen has Back and Main menu, driven by scripted input' {
    BeforeAll {
        $script:dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-nav-' + [guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Path $script:dir | Out-Null
        $script:set = Join-Path $script:dir 'settings.json'
        '{"resourceGroup":"rg-test","workspace":{"name":"ws-test"},"subscriptionId":"00000000-0000-0000-0000-000000000000"}' | Set-Content $script:set
        function script:Invoke-Scripted([string[]]$Keys) {
            $in = Join-Path $script:dir 'input.txt'
            $Keys | Set-Content -LiteralPath $in
            $sw = [IO.StringWriter]::new(); $old = [Console]::Out
            [Console]::SetOut($sw)
            try {
                InModuleScope AbstractSentinel {
                    Mock Get-AbsAccount { [pscustomobject]@{ User = 'tester'; SubscriptionId = '00000000-0000-0000-0000-000000000000'; SubscriptionName = 'Lab'; TenantId = 't' } }
                    Mock Invoke-AbsRest {
                        if ($Path -like '*Microsoft.ResourceGraph*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ data = @([pscustomobject]@{ name = 'rg-one'; id = '/subscriptions/0/resourceGroups/rg-one'; location = 'eastus'; resourceGroup = 'rg-one'; tags = $null }) }; Text = '{}'; Headers = @{} } }
                        return [pscustomobject]@{ Status = 404; Json = $null; Text = ''; Headers = @{} }
                    }
                }
                $code = Invoke-AbstractSentinel -PassThru -Arguments @('--input-file', $in, '--no-update-check', '--settings', $script:set, '--report-dir', $script:dir, '--base', $script:Base)
            } finally { [Console]::SetOut($old) }
            return [pscustomobject]@{ Code = $code; Out = $sw.ToString() }
        }
    }
    AfterAll { Remove-Item $script:dir -Recurse -Force -ErrorAction SilentlyContinue }
    It 'the main menu lists the global keys and Q quits' {
        $r = Invoke-Scripted @('Q')
        $r.Code | Should -Be 0
        $r.Out | Should -Match 'Main menu'
        $r.Out | Should -Match 'S Settings'
        $r.Out | Should -Match 'Q Quit'
    }
    It 'screen <path> shows the breadcrumb, Back and Main menu, and both keys work' -TestCases @(
        @{ path = '1' }, @{ path = '3' }, @{ path = '4' }, @{ path = '5' }, @{ path = '6' }, @{ path = '7' }, @{ path = '8' }, @{ path = '9' },
        @{ path = 'A' }, @{ path = 'S' }, @{ path = '4,1' }, @{ path = '5,1' }, @{ path = 'A,3' }, @{ path = 'A,3,2' }, @{ path = 'S,9' }
    ) {
        param($path)
        $keys = @($path -split ',')
        # Back from the deepest screen, then Main menu from the one above it, then quit.
        $r = Invoke-Scripted ($keys + @('B') + $(if ($keys.Count -gt 1) { @('M') } else { @() }) + @('Q'))
        $r.Code | Should -Be 0
        $r.Out | Should -Match 'B Back'
        $r.Out | Should -Match 'M Main menu'
        $r.Out | Should -Match "Main menu $([char]0x203A) |Main menu > "
        ([regex]::Matches($r.Out, 'Choose')).Count | Should -BeGreaterThan $keys.Count
    }
    It 'W saves the settings file from a screen deep in the menu' {
        Remove-Item -LiteralPath $script:set -ErrorAction SilentlyContinue
        '{"resourceGroup":"rg-saved","workspace":{"name":"ws-test"},"subscriptionId":"00000000-0000-0000-0000-000000000000"}' | Set-Content $script:set
        $r = Invoke-Scripted @('5', 'W', 'M', 'Q')
        $r.Out | Should -Match 'Saved .*settings.json \(no secrets\)'
        (Get-Content $script:set -Raw | ConvertFrom-Json).intake.fallbackTable | Should -Be ''
    }
    It '? shows help and an unknown key is answered, not ignored' {
        $r = Invoke-Scripted @('4', '?', 'zzz', 'B', 'Q')
        $r.Out | Should -Match 'Keys on every screen'
        $r.Out | Should -Match "'zzz' is not on this screen"
    }
    It 'a pick list offers Create new and filters with /text' {
        $r = Invoke-Scripted @('A', '3', '/rg-o', 'B', 'M', 'Q')
        $r.Out | Should -Match '\+ Create new'
        $r.Out | Should -Match "Filter 'rg-o': 2 of 2"
        $r.Out | Should -Match 'rg-one'
    }
}

Describe 'the one opt-in role grant: Sentinel permission to run playbooks' {
    BeforeEach { New-TestState }
    It 'without the opt-in, a non-interactive run grants nothing and prints the az command for an administrator' {
        InModuleScope AbstractSentinel {
            $script:S.NonInteractive = $true; $script:S.Settings.resourceGroup = 'rg-pb'
            Mock Invoke-AbsRest {
                if ($Path -like "/v1.0/servicePrincipals*") { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ id = '11111111-2222-3333-4444-555555555555'; displayName = 'Azure Security Insights' }; Text = '{}'; Headers = @{} } }
                if ($Method -eq 'PUT') { throw 'must not grant without the opt-in' }
                return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @() }; Text = '{}'; Headers = @{} }
            }
            $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
            try { $r = Install-AbsAutomationGrant } finally { [Console]::SetOut($old) }
            $r | Should -BeFalse
            $o = $sw.ToString()
            $o | Should -Match 'Microsoft Sentinel Automation Contributor'
            $o | Should -Match 'Azure Security Insights'
            $o | Should -Match "az role assignment create --assignee-object-id 11111111-2222-3333-4444-555555555555 --assignee-principal-type ServicePrincipal --role 'Microsoft Sentinel Automation Contributor' --scope /subscriptions/[-0]+/resourceGroups/rg-pb"
        }
    }
    It 'with --grant-automation-role but no right to assign roles, it refuses and prints the command' {
        InModuleScope AbstractSentinel {
            $script:S.NonInteractive = $true; $script:S.Yes = $true; $script:S.Settings.resourceGroup = 'rg-pb'
            Set-AbsFromFlags -Flags @{ 'grant-automation-role' = $true } -Params @()
            $script:S.Settings.playbooks.grantSentinelAutomationRole | Should -BeTrue
            Mock Invoke-AbsRest {
                if ($Path -like "/v1.0/servicePrincipals*") { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ id = 'sp1' }; Text = '{}'; Headers = @{} } }
                if ($Path -like '*Microsoft.Authorization/permissions*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @([pscustomobject]@{ actions = @('*'); notActions = @('Microsoft.Authorization/*/Write') }) }; Text = '{}'; Headers = @{} } }
                if ($Method -eq 'PUT') { throw 'must not grant without the right' }
                return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @() }; Text = '{}'; Headers = @{} }
            }
            $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
            try { $r = Install-AbsAutomationGrant } finally { [Console]::SetOut($old) }
            $r | Should -BeFalse
            $sw.ToString() | Should -Match 'cannot create role assignments'
            $sw.ToString() | Should -Match 'az role assignment create'
        }
    }
}

Describe 'Discovery through the same tool' {
    BeforeEach { New-TestState }
    It 'discovery remove previews the role assignments, records and the group, and changes nothing under --what-if' {
        InModuleScope AbstractSentinel {
            $script:S.WhatIf = $true; $script:S.Settings.resourceGroup = 'rg-disc'
            Mock Invoke-AbsRest {
                if ($Method -ne 'GET') { throw "must not $Method under --what-if" }
                if ($Path -like '*/resources?*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @([pscustomobject]@{ id = '/subscriptions/0/resourceGroups/rg-disc/providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-sentinel-discovery-ab12'; type = 'Microsoft.ManagedIdentity/userAssignedIdentities'; name = 'abstract-sentinel-discovery-ab12' }) }; Text = '{}'; Headers = @{} } }
                if ($Path -like '*userAssignedIdentities/*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ properties = [pscustomobject]@{ principalId = 'p1' } }; Text = '{}'; Headers = @{} } }
                if ($Path -like '*roleAssignments*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @([pscustomobject]@{ id = '/subscriptions/0/resourceGroups/ws-rg/providers/Microsoft.Authorization/roleAssignments/r1'; properties = [pscustomobject]@{ scope = '/subscriptions/0/resourceGroups/ws-rg' } }, [pscustomobject]@{ id = '/subscriptions/0/providers/Microsoft.Authorization/roleAssignments/r2'; properties = [pscustomobject]@{ scope = '/subscriptions/0' } }) }; Text = '{}'; Headers = @{} } }
                return [pscustomobject]@{ Status = 404; Json = $null; Text = ''; Headers = @{} }
            }
            $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
            try { $r = Remove-AbsDiscoveryAzure } finally { [Console]::SetOut($old) }
            $r | Should -BeTrue
            $o = $sw.ToString()
            $o | Should -Match 'role assignment of abstract-sentinel-discovery-ab12 on /subscriptions/0/resourceGroups/ws-rg'
            $o | Should -Match 'deployments/sentinel-discovery-roles-ab12'
            $o | Should -Match 'deployments/sentinel-discovery-reader-ab12'
            $o | Should -Match 'Delete  resource group rg-disc'
        }
    }
    It '--start discovery opens the menu at the Discovery section' {
        $dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-start-' + [guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Path $dir | Out-Null
        'Q' | Set-Content (Join-Path $dir 'in.txt')
        InModuleScope AbstractSentinel { Mock Get-AbsAccount { [pscustomobject]@{ User = 'tester'; SubscriptionId = '0'; SubscriptionName = 'Lab'; TenantId = 't' } } }
        $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
        try { $code = Invoke-AbstractSentinel -PassThru -Arguments @('--start', 'discovery', '--input-file', (Join-Path $dir 'in.txt'), '--no-update-check', '--report-dir', $dir, '--base', $script:Base) } finally { [Console]::SetOut($old) }
        $code | Should -Be 0
        $sw.ToString() | Should -Match "9\. Discovery"
        $sw.ToString() | Should -Match "Main menu $([char]0x203A) 9\. Discovery|Main menu > 9\. Discovery"
        Remove-Item $dir -Recurse -Force
    }
}

Describe 'round 6 review fixes' {
    BeforeEach { New-TestState }
    It 'the deployment progress is a flat list of rows, whatever the number of operations, and durations are numbers' {
        InModuleScope AbstractSentinel {
            foreach ($n in 0, 1, 2) {
                $ops = @(for ($i = 0; $i -lt $n; $i++) { [pscustomobject]@{ properties = [pscustomobject]@{ targetResource = [pscustomobject]@{ resourceType = 'Microsoft.Insights/dataCollectionRules'; resourceName = "r$i" }; provisioningState = 'Succeeded'; timestamp = '2026-12-05T12:00:00Z'; duration = 'PT1M2.5S' } } })
                Mock Get-AbsArm { [pscustomobject]@{ value = $ops } }
                $rows = @(Get-AbsDeploymentProgress '/x')
                $rows.Count | Should -Be $n
                foreach ($r in $rows) { $r | Should -BeOfType [pscustomobject]; $r.state | Should -Be 'Succeeded'; $r.seconds | Should -BeOfType [double]; $r.seconds | Should -Be 62.5 }
            }
            'x' -match '(x)' | Out-Null
            [void](ConvertFrom-AbsDuration 'PT5S')
            $Matches[1] | Should -Be 'x'   # the caller's $Matches is left alone
        }
    }
    It 'a run whose step writes an error exits 1, not 0' {
        $dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-err-' + [guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Path $dir | Out-Null
        InModuleScope AbstractSentinel {
            Mock Get-AbsAccount { [pscustomobject]@{ User = 'tester'; SubscriptionId = '0'; SubscriptionName = 'Lab'; TenantId = 't' } }
            Mock Show-AbsVersions { Write-Error 'a step wrote an error'; return , @() }
        }
        $code = Invoke-AbstractSentinel -PassThru -Arguments @('versions', '--non-interactive', '--no-update-check', '--report-dir', $dir, '--base', $script:Base)
        $code | Should -Be 1
        Remove-Item $dir -Recurse -Force
    }
    It 'redacts a key_value it was never told about' {
        InModuleScope AbstractSentinel {
            Protect-AbsText '{"key_value":"FAKE-unregistered-123456"}' | Should -Not -Match 'FAKE-unregistered'
        }
    }
    It 'HTML-encodes the account and the resource group in the run report' {
        InModuleScope AbstractSentinel {
            $rec = [ordered]@{ steps = @(); created = @(); removed = @(); timeline = @(); operations = @(); whatIf = $false; exitCode = 0; command = 'x'; engine = 'Azure CLI'; version = '1'
                started = 's'; ended = 'e'; templatesFrom = 'b'; log = 'l'
                account = [ordered]@{ user = '<script>alert(1)</script>'; subscription = 'S&P'; subscriptionId = '0' }
                settings = [pscustomobject]@{ resourceGroup = 'rg<b>'; workspace = [pscustomobject]@{ name = 'ws"x' } } }
            $h = Get-AbsHtmlReport $rec
            $h | Should -Not -Match '<script>alert'
            $h | Should -Match '&lt;script&gt;'
            $h | Should -Match 'rg&lt;b&gt;'
        }
    }
    It 'creates private files with mode 600 from the start' -Skip:$IsWindows {
        InModuleScope AbstractSentinel {
            $f = New-AbsPrivateFile
            [int](Get-Item -LiteralPath $f).UnixFileMode | Should -Be 384   # 0600
            Remove-Item -LiteralPath $f
        }
    }
    It 'refuses a group named in ABSTRACT_SENTINEL_PROTECTED_GROUPS, and the shipped module names none' {
        InModuleScope AbstractSentinel {
            $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS = 'lab-ro-group'
            try {
                Mock Connect-AbsAzure { $null }
                $script:S.Settings.resourceGroup = 'lab-ro-group'
                { Initialize-AbsResourceGroup } | Should -Throw '*read-only for this tool*'
            } finally { $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS = $null }
        }
        (Get-Content (Join-Path $script:Base '_cli/abstract-sentinel/AbstractSentinel.psm1') -Raw) | Should -Not -Match 'abstract-sentinel-solution-lab'
    }
    It 'saves the settings only when the run changed them, never on a read-only run' {
        $dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-save-' + [guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Path $dir | Out-Null
        $set = Join-Path $dir 's.json'
        '{"resourceGroup":"rg1","intake":{"fallbackTable":"whenNeeded"}}' | Set-Content $set
        $before = (Get-Item $set).LastWriteTimeUtc
        Start-Sleep -Milliseconds 50
        $code = Invoke-AbstractSentinel -PassThru -Arguments @('list', 'items', '--settings', $set, '--resource-group', 'other', '--no-update-check', '--report-dir', $dir, '--base', $script:Base)
        $code | Should -Be 0
        (Get-Item $set).LastWriteTimeUtc | Should -Be $before
        (Get-Content $set -Raw | ConvertFrom-Json).resourceGroup | Should -Be 'rg1'
        Remove-Item $dir -Recurse -Force
    }
}

Describe 'release pinning: the manifest of a release is checked against its published checksum' {
    BeforeEach { New-TestState }
    It 'reads the tag from a release base and checks the manifest against the release asset' {
        InModuleScope AbstractSentinel {
            Get-AbsBaseTag 'https://raw.githubusercontent.com/o/r/abstract-sentinel-v1.2.3/templates/azure' | Should -Be 'abstract-sentinel-v1.2.3'
            Get-AbsBaseTag 'https://raw.githubusercontent.com/o/r/main/templates/azure' | Should -Be ''
            $f = New-AbsPrivateFile; Set-Content -LiteralPath $f -Value '{"name":"abstract-sentinel"}'
            $sha = Get-AbsSha256 $f
            $base = 'https://raw.githubusercontent.com/o/r/abstract-sentinel-v1.2.3/templates/azure'
            Mock Invoke-WebRequest { [pscustomobject]@{ Content = "$sha  manifest.json" } }
            Test-AbsManifestChecksum -Base $base -ManifestPath $f | Should -Be 'verified'
            Mock Invoke-WebRequest { [pscustomobject]@{ Content = ('0' * 64) + '  manifest.json' } }
            { Test-AbsManifestChecksum -Base $base -ManifestPath $f } | Should -Throw '*does not match its published checksum*'
            Mock Invoke-WebRequest { throw '404' }
            { Test-AbsManifestChecksum -Base $base -ManifestPath $f } | Should -Throw '*publishes no manifest checksum*'
            Test-AbsManifestChecksum -Base '/a/folder' -ManifestPath $f | Should -Be 'not a release'
            Remove-Item -LiteralPath $f
        }
    }
}
