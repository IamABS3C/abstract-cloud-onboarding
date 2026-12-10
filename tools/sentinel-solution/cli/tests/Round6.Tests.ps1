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

Describe 'Antigravity review of #106: each finding has a test that failed before its fix' {
    BeforeEach { New-TestState }
    AfterEach { $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS = '' }
    It '9. discovery remove refuses a protected group and a group that is not a Discovery group, and sends no DELETE' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.resourceGroup = 'rg-x'; $script:S.NonInteractive = $true; $script:S.Yes = $true
            $script:deletes = 0
            Mock Invoke-AbsRest {
                if ($Method -eq 'DELETE') { $script:deletes++ }
                if ($Path -like '*/resources?*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @([pscustomobject]@{ id = '/subscriptions/0/resourceGroups/rg-x/providers/Microsoft.Compute/virtualMachines/vm1'; type = 'Microsoft.Compute/virtualMachines'; name = 'vm1' }) }; Text = '{}'; Headers = @{} } }
                return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ value = @() }; Text = '{}'; Headers = @{} }
            }
            Mock Connect-AbsAzure { $true }
            Remove-AbsDiscoveryAzure | Should -BeFalse
            $script:S.Steps[-1].detail | Should -Match 'not a Discovery group'
            $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS = 'keep-me,rg-x'
            Remove-AbsDiscoveryAzure | Should -BeFalse
            $script:S.Steps[-1].detail | Should -Be 'protected group'
            $script:deletes | Should -Be 0
        }
    }
    It '9. no PUT, PATCH or DELETE reaches a protected group, whatever command sends it' {
        InModuleScope AbstractSentinel {
            $env:ABSTRACT_SENTINEL_PROTECTED_GROUPS = 'keep-me'
            Mock Get-AbsToken { 't' }
            Mock Invoke-AbsHttp { [pscustomobject]@{ Status = 200; Json = $null; Text = ''; Headers = @{} } }
            { Invoke-AbsRest -Method DELETE -Path '/subscriptions/0/resourceGroups/keep-me/providers/Microsoft.Insights/workbooks/w?api-version=1' } | Should -Throw '*read-only*'
            { Invoke-AbsRest -Method PUT -Path '/subscriptions/0/resourceGroups/KEEP-ME?api-version=1' } | Should -Throw '*read-only*'
            { Invoke-AbsRest -Method GET -Path '/subscriptions/0/resourceGroups/keep-me?api-version=1' } | Should -Not -Throw
            Should -Invoke Invoke-AbsHttp -Times 1 -Exactly
        }
    }
    It '3. the list reads survive a missing answer or an error object under StrictMode 3 and ErrorAction Stop' {
        InModuleScope AbstractSentinel {
            $ErrorActionPreference = 'Stop'
            Mock Get-AbsArm { $null }
            { @(Get-AbsDeploymentProgress '/x') } | Should -Not -Throw
            Mock Get-AbsArm { [pscustomobject]@{ value = @([pscustomobject]@{ properties = [pscustomobject]@{ targetResource = [pscustomobject]@{ resourceType = 't'; resourceName = 'n' }; provisioningState = 'Running' } }) } }
            $rows = @(Get-AbsDeploymentProgress '/x'); $rows.Count | Should -Be 1; $rows[0].seconds | Should -Be 0
            @(Get-AbsList $null).Count | Should -Be 0
            @(Get-AbsList ([pscustomobject]@{ error = [pscustomobject]@{ code = 'AuthorizationFailed' } })).Count | Should -Be 0
            @(Get-AbsList ([pscustomobject]@{ value = @(1, 2) })).Count | Should -Be 2
            $script:S.Settings.keyVault.name = 'kv1'; $script:S.Settings.resourceGroup = 'rg'
            { Test-AbsDeletedVault } | Should -Not -Throw
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 403; Json = [pscustomobject]@{ error = [pscustomobject]@{ code = 'AuthorizationFailed' } }; Text = ''; Headers = @{} } }
            { Test-AbsAutomationGrant } | Should -Not -Throw
            { Show-AbsResourceView -Kind 'tenant' -Resource ([pscustomobject]@{ name = 't'; id = 't'; location = ''; resourceGroup = ''; label = 't' }) *> $null } | Should -Not -Throw
        }
    }
    It '2. a wait that never sees a run of its own is a timeout, never the earlier run''s Succeeded and outputs' {
        InModuleScope AbstractSentinel {
            $script:S.PollSeconds = 0
            # One poll reads the earlier run's record, then the deadline passes (as the reviewer reproduced it).
            Mock Start-Sleep { $script:WaitArgs.deadline = (Get-Date).AddSeconds(-1) }
            Mock Get-AbsDeploymentProgress { @() }
            Mock Get-AbsArm { [pscustomobject]@{ id = '/s/stack'; properties = [pscustomobject]@{ provisioningState = 'Succeeded'; deploymentId = '/old/dep'; outputs = [pscustomobject]@{ x = [pscustomobject]@{ value = 'stale' } } } } }
            $r = Wait-AbsDeployment -ResourceGroup 'rg' -Name 'n' -Stack 'abstract-sentinel-data' -PreviousDeployment '/old/dep' -TimeoutMinutes 5
            $r.State | Should -Not -Be 'Succeeded'
            $r.Outputs.Count | Should -Be 0
        }
    }
    It '2. an Az PowerShell job that fails before Azure starts a run is reported as failed with its reason' {
        InModuleScope AbstractSentinel {
            $script:S.PollSeconds = 0
            Mock Start-Sleep { }
            Mock Get-AbsArm { $null }
            $job = Start-ThreadJob { throw 'InvalidTemplate: the template is not valid' }
            $null = Wait-Job $job -Timeout 30
            $r = Wait-AbsDeployment -ResourceGroup 'rg' -Name 'n' -TimeoutMinutes 1 -Job $job
            $r.State | Should -Be 'Failed'
            $r.Error | Should -Match 'InvalidTemplate'
            Remove-Job $job -Force
        }
    }
    It '4. a piece installed inside the content stack shows as installed, matched by name or by display name' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.resourceGroup = 'rg'
            $item = Get-AbsItem -Id 'rule-finding'
            $guid = '11111111-2222-3333-4444-555555555555'
            $rid = "/subscriptions/0/resourceGroups/rg/providers/Microsoft.OperationalInsights/workspaces/ws/providers/Microsoft.SecurityInsights/alertRules/$guid"
            Mock Get-AbsArm {
                if ($Path -like '*deploymentStacks/abstract-sentinel-content-stack*') { return [pscustomobject]@{ properties = [pscustomobject]@{ resources = @([pscustomobject]@{ id = $rid }) } } }
                if ($Path -like '*deploymentStacks/abstract-sentinel-data*') { return [pscustomobject]@{ properties = [pscustomobject]@{ resources = @([pscustomobject]@{ id = '/subscriptions/0/resourceGroups/rg/providers/Microsoft.Insights/dataCollectionRules/abstract-dcr' }) } } }
                if ($Path -like "*alertRules/$guid*") { return [pscustomobject]@{ properties = [pscustomobject]@{ displayName = 'Abstract Security - Finding' } } }
                return $null
            }
            (Get-AbsTemplateStatus $item).State | Should -Be 'installed'
            @(Get-AbsStackHeld $item) | Should -Be @($rid)
            # found live (run 521): an item whose template only names another resource must not claim it
            @(Get-AbsStackHeld (Get-AbsItem -Id 'abstract-destination')).Count | Should -Be 0
        }
    }
    It '4. update of solution after a stack install runs the two stacks instead of refusing' {
        InModuleScope AbstractSentinel {
            $script:calls = @()
            Mock Initialize-AbsResourceGroup { $true }
            Mock Get-AbsArm { $null }
            $real = ${function:Install-AbsTemplateItem}
            Mock Install-AbsTemplateItem { $script:calls += $Item.id; return $true } -ParameterFilter { $Item.id -in 'intake', 'content' }
            $script:S.Settings.resourceGroup = 'rg'
            & $real -Item (Get-AbsItem -Id 'solution') -Action 'update' | Should -BeTrue
            $script:calls | Should -Be @('intake', 'content')
        }
    }
    It '4. kept items are per stack and saved only after the deployment succeeds; the setting says turned-off parts are kept' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.resourceGroup = 'rg'
            $wb = '/subscriptions/0/resourceGroups/rg/providers/Microsoft.Insights/workbooks/w1'
            Mock Get-AbsArm {
                if ($Path -like '*deploymentStacks/abstract-sentinel-content-stack*') { return [pscustomobject]@{ properties = [pscustomobject]@{ resources = @([pscustomobject]@{ id = $wb }) } } }
                if ($Path -like '*workbooks/w1*') { return [pscustomobject]@{ id = $wb } }
                return $null
            }
            Show-AbsStackDiff -Stack ([pscustomobject]@{ Name = 'abstract-sentinel-content-stack' }) -Changes @() *> $null
            @(Get-AbsKept 'abstract-sentinel-content-stack').Count | Should -Be 0     # not saved by a preview
            Show-AbsStackDiff -Stack ([pscustomobject]@{ Name = 'abstract-sentinel-data' }) -Changes @() *> $null
            @(Get-AbsKept 'abstract-sentinel-data') | Should -Not -Contain $wb       # the data stack never lists the content stack's items
            $script:S.Settings.install['kept'] = @($wb, '/subscriptions/0/resourceGroups/rg/providers/Microsoft.Insights/dataCollectionRules/d1')
            @(Get-AbsKept 'abstract-sentinel-content-stack') | Should -Be @($wb)
            @(Get-AbsKept 'abstract-sentinel-data') | Should -Be @('/subscriptions/0/resourceGroups/rg/providers/Microsoft.Insights/dataCollectionRules/d1')
        }
        (Get-Content (Join-Path $script:Base '_cli/abstract-sentinel/AbstractSentinel.psm1') -Raw) | Should -Not -Match 'is removed on the next install'
    }
    It '5. Back on the Region picker creates nothing and leaves the settings as they were' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.resourceGroup = 'rg-before'; $script:S.Settings.location = 'eastus'
            Mock Read-AbsValue { 'rg-new' }
            Mock Select-AbsRegion { '' }
            Mock Invoke-AbsItem { throw 'must not install' }
            New-AbsPickedResource -Kind 'resource-group' *> $null
            $script:S.Settings.resourceGroup | Should -Be 'rg-before'
            $script:S.Settings.location | Should -Be 'eastus'
        }
    }
    It '5. a service principal is deleted through Microsoft Graph, and a handler''s settings are put back' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsDependents { @() }
            Mock Read-AbsValue { 'sp' }
            Mock Confirm-AbsChange { $true }
            Mock Invoke-AbsRest { $script:sent = "$Resource $Method $Path"; [pscustomobject]@{ Status = 204; Json = $null; Text = ''; Headers = @{} } }
            Remove-AbsPickedResource -Kind 'service-principal' -Resource ([pscustomobject]@{ name = 'sp'; id = 'aaaaaaaa-0000-0000-0000-000000000000'; label = 'sp' }) *> $null
            $script:sent | Should -Be 'graph DELETE /v1.0/servicePrincipals/aaaaaaaa-0000-0000-0000-000000000000'
            $script:S.Settings.resourceGroup = 'mine'
            [void](Invoke-AbsWithSettings -Kind 'resource-group' -Resource ([pscustomobject]@{ name = 'other' }) -Script { $script:S.Settings.resourceGroup })
            $script:S.Settings.resourceGroup | Should -Be 'mine'
        }
    }
    It '6. a multi-select and a one-of prompt take B (no change) and M (Main menu)' {
        InModuleScope AbstractSentinel {
            $script:S.Input = [System.Collections.Generic.Queue[string]]::new()
            $c = @([pscustomobject]@{ value = 'a'; label = 'A' }, [pscustomobject]@{ value = 'b'; label = 'B item' })
            $script:S.Input.Enqueue('B'); $r = Select-AbsMany 'Pick' $c @('a') 6> $null; @($r) | Should -Be @('a')
            $script:S.Input.Enqueue('M'); { Select-AbsMany 'Pick' $c @('a') } | Should -Throw 'abs-nav:main'
            $script:S.Input.Enqueue('B'); Select-AbsOne 'One' $c 1 -BackValue 'b' | Should -Be 'b'
            $script:S.Input.Enqueue('M'); { Select-AbsOne 'One' $c 1 } | Should -Throw 'abs-nav:main'
            $script:S.Nav.Clear(); $script:S.Nav.Add('Azure resources')
            Get-AbsBreadcrumb | Should -Match 'Azure resources'
        }
    }
    It '7. the transcript file is private (600) from the start and is deleted when the run stops early' -Skip:$IsWindows {
        InModuleScope AbstractSentinel {
            $script:S.Transcript = $true; $script:S.ReportDir = Join-Path ([IO.Path]::GetTempPath()) ('abs-tr-' + [guid]::NewGuid().ToString('n'))
            Start-AbsRunLog
            $tp = $script:S.TranscriptPath
            $tp | Should -Not -BeNullOrEmpty
            [int][System.IO.File]::GetUnixFileMode($tp) | Should -Be 384
            [int][System.IO.File]::GetUnixFileMode($script:S.LogPath) | Should -Be 384
            Clear-AbsTranscript
            Test-Path $tp | Should -BeFalse
            Remove-Item $script:S.ReportDir -Recurse -Force
        }
    }
    It '10. --parameters-file keeps arrays and objects, leaves out nulls and secrets' {
        $f = Join-Path ([IO.Path]::GetTempPath()) ('abs-pf-' + [guid]::NewGuid().ToString('n') + '.json')
        '{"parameters":{"arr":{"value":["a","b"]},"obj":{"value":{"k":"v"}},"bareNull":null,"clientSecret":{"value":"s3cret"},"n":{"value":3}}}' | Set-Content $f
        InModuleScope AbstractSentinel -Parameters @{ f = $f } {
            param($f)
            Set-AbsFromFlags -Flags @{ 'parameters-file' = $f; piece = 'rule-finding' } -Params @() *> $null
            $pp = $script:S.Settings.pieceParameters['rule-finding']
            @($pp['arr']) | Should -Be @('a', 'b')
            $pp['obj']['k'] | Should -Be 'v'
            $pp['n'] | Should -Be 3
            $pp.Contains('bareNull') | Should -BeFalse
            $pp.Contains('clientSecret') | Should -BeFalse
        }
        Remove-Item $f
    }
    It '11. an ARM parameters file from before round 6, with neither fallbackTable nor excludeAsimFromAbstractTable, stays always' {
        $f = Join-Path ([IO.Path]::GetTempPath()) ('abs-arm-' + [guid]::NewGuid().ToString('n') + '.json')
        '{"parameters":{"workspaceName":{"value":"ws"},"enableAsim":{"value":true}}}' | Set-Content $f
        InModuleScope AbstractSentinel -Parameters @{ f = $f } {
            param($f)
            Import-AbsArmParameters -Settings $script:S.Settings -Path $f *> $null
            Get-AbsEffectiveFallback $script:S.Settings | Should -Be 'always'
        }
        Remove-Item $f
    }
}

Describe 'live option matrix on the ACME test bed: each defect it found has a test that failed before its fix' {
    BeforeEach { New-TestState }
    It 'setup install with no --items gets an empty list as $null from the command line and still works under StrictMode' {
        InModuleScope AbstractSentinel {
            $ErrorActionPreference = 'Stop'
            $script:S.NonInteractive = $true; $script:S.Yes = $true
            Mock Get-AbsSetupStatus { , @([pscustomobject]@{ Id = 'az-ext'; Name = 'ext'; Kind = 'az-extension'; State = 'missing'; Want = '1'; Have = '-' }) }
            Mock Show-AbsRows { }
            Mock Invoke-AbsAzCli { [pscustomobject]@{ ExitCode = 0; Out = ''; Err = '' } }
            Mock Connect-AbsAzure { $true }
            Mock Get-AbsAccessStatus { , @() }
            $only = Split-AbsList ''      # what `setup install` passes when --items is absent
            { Invoke-AbsSetup -Action install -Only $only } | Should -Not -Throw
        }
    }
    It '--param solution.NAME=VALUE and intake/content.NAME=VALUE reach the full template, typed, and an unknown name is refused (ARM what-if, evidence 547)' {
        InModuleScope AbstractSentinel {
            $script:S.NonInteractive = $true
            Mock Get-AbsWorkspaceRegion { 'eastus' }
            $s = $script:S.Settings
            $s.pieceParameters = [ordered]@{ solution = [ordered]@{ enableAsim = 'true'; customTablePlan = 'Basic'; deployContent = 'false' }; content = [ordered]@{ verdictCloseBenign = 'true' } }
            $i = Get-AbsItemParameters -Item (Get-AbsItem -Id 'intake')
            $i.enableAsim | Should -BeOfType [bool]
            $i.enableAsim | Should -BeTrue
            $i.customTablePlan | Should -Be 'Basic'
            $c = Get-AbsItemParameters -Item (Get-AbsItem -Id 'content')
            $c.enableAsim | Should -BeTrue
            $c.verdictCloseBenign | Should -BeTrue
            $c.deployContent | Should -BeFalse          # the person's choice: the content stack deploys no content
            $c.deployPlaybooks | Should -BeFalse        # playbooks stay their own item
            $i.deployDataPlane | Should -BeTrue         # the data stack is still the data stack
            $s.pieceParameters = [ordered]@{ solution = [ordered]@{ notAParameter = 'x' } }
            { Get-AbsItemParameters -Item (Get-AbsItem -Id 'intake') } | Should -Throw '*notAParameter*'
        }
    }
    It 'a stack holding a type the version map lacks no longer stops the run, and nested workspace types read with the template''s version (ARM what-if, evidence 547)' {
        InModuleScope AbstractSentinel {
            Set-StrictMode -Version 3
            { Get-AbsApiVersion 'Microsoft.Example/notInTheMap' } | Should -Not -Throw
            Get-AbsApiVersion 'Microsoft.Example/notInTheMap' | Should -Be '2021-04-01'
            Get-AbsApiVersion 'Microsoft.OperationalInsights/workspaces/savedSearches' | Should -Be '2022-10-01'
            Get-AbsApiVersion 'Microsoft.OperationalInsights/workspaces/tables' | Should -Be '2022-10-01'
            Get-AbsApiVersion 'Microsoft.Insights/diagnosticSettings' | Should -Be '2021-05-01-preview'
        }
    }
    It 'every label in a searchable Spectre list survives Spectre''s own search highlight, whatever is typed (interactive pty, evidence 545)' {
        if (-not (Get-Module -ListAvailable PwshSpectreConsole)) { Set-ItResult -Skipped -Because 'PwshSpectreConsole is not installed'; return }
        Import-Module PwshSpectreConsole -ErrorAction Stop
        InModuleScope AbstractSentinel {
            $script:S.Spectre = $true; $script:S.NonInteractive = $false
            $script:seen = [System.Collections.Generic.List[string]]::new()
            Mock Read-SpectreSelection -RemoveParameterType Color { foreach ($c in $Choices) { $script:seen.Add([string]$c) }; return $Choices[0] }
            Mock Show-AbsStatusBar { }
            Mock Write-AbsHeading { }
            Mock Test-AbsNoTerminal { $false }
            [void](Show-AbsScreen -Title 'T' -Choices @([pscustomobject]@{ value = 'a'; label = 'Setup checks' }, [pscustomobject]@{ value = 'b'; label = 'A name with [brackets]' }))
            [void](Select-AbsOne -Question 'Q' -Choices @([pscustomobject]@{ value = 'a'; label = 'x [y]' }))
            $script:seen.Count | Should -BeGreaterThan 3
            $style = [Spectre.Console.Style]::new([Spectre.Console.Color]::Red)
            # Highlight is internal to Spectre.Console; it is what the search prompt calls on every label as you type.
            $hl = [Spectre.Console.StringExtensions].GetMethod('Highlight', [Reflection.BindingFlags]'Static,NonPublic')
            $hl | Should -Not -BeNullOrEmpty
            foreach ($label in $script:seen) {
                foreach ($typed in 'Q', 'Quit', 'Back', 'zz', 'y') {
                    $h = $hl.Invoke($null, @($label, $typed, $style))
                    { [void][Spectre.Console.Markup]::new($h) } | Should -Not -Throw -Because "label '$label' with '$typed' typed"
                }
            }
        }
    }
}

Describe 'the legacy --content list refuses a part it does not know (round 6, evidence 555)' {
    BeforeEach { New-TestState }
    It 'keeps the known parts and refuses parser, which used to be dropped and turned the parsers off without a word' {
        InModuleScope AbstractSentinel {
            Set-AbsFromFlags -Flags @{ 'content-parts' = 'parsers,analytics-rules' } -Params @()
            @($script:S.Settings.content.parts) | Should -Be @('parsers', 'analytics-rules')
            { Set-AbsFromFlags -Flags @{ 'content-parts' = 'parser,analytics-rules' } -Params @() } | Should -Throw '*parser*connector, parsers, analytics-rules*'
        }
    }
}

Describe 'the keyvault item says where the playbooks key really sits (playbook-connections.bicep)' {
    BeforeEach { New-TestState }
    It 'names the abstractsecurity connection and the rerun, and no longer says the playbooks read the vault when they run' {
        InModuleScope AbstractSentinel {
            $w = [string](Get-AbsItem -Id 'keyvault').what
            $w | Should -Not -Match 'read the key from it when they run'
            $w | Should -Match 'abstractsecurity-'
            $w | Should -Match 'rerun'
        }
    }
}

Describe 'the destination step gets the Abstract key before it makes a client secret (evidence 557)' {
    BeforeEach { New-TestState }
    It 'with no Abstract key it stops before any client secret is made' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.abstract.vendorAccountId = 'lab'
            Mock Connect-AbsAzure { }
            Mock Get-AbsDestinationTargets { , @([pscustomobject]@{ Family = ''; Rule = 'abstract-dcr'; Name = 'Microsoft Sentinel' }) }
            Mock Get-AbsDestinationFields { [ordered]@{ tenant_id = 't' } }
            Mock Get-AbsVaultSecret { $null }
            Mock New-AbsClientSecret { ConvertTo-AbsSecure 'x' }
            Mock Get-AbsApiKey { throw 'No Abstract API key: store one in Key Vault' }
            { Install-AbsDestination } | Should -Throw '*No Abstract API key*'
            Should -Invoke New-AbsClientSecret -Times 0 -Exactly
        }
    }
}

Describe 'content remove of an item whose deployment made more than one resource (evidence 558)' {
    BeforeEach { New-TestState }
    It 'previews and deletes each resource instead of stopping on a nested list of ids' {
        InModuleScope AbstractSentinel {
            $rg = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/Microsoft.OperationalInsights/workspaces/ws'
            $a = "$rg/savedSearches/AbstractSecurityParserA"; $b = "$rg/savedSearches/AbstractSecurityParserB"
            $item = [pscustomobject]@{ id = 'parser'; label = 'Parser'; section = 'content'; deployment = 'abstract-piece-parser'; kind = 'template'
                own = @([pscustomobject]@{ type = 'Microsoft.OperationalInsights/workspaces/savedSearches' }) }
            $dep = [pscustomobject]@{ properties = [pscustomobject]@{ outputResources = @([pscustomobject]@{ id = $a }, [pscustomobject]@{ id = $b }) } }
            Mock Connect-AbsAzure { }
            Mock Get-AbsTemplateStatus { [pscustomobject]@{ State = 'installed'; Deployment = $dep } }
            Mock Get-AbsArm { [pscustomobject]@{ id = 'x' } }
            Mock Confirm-AbsChange { $true }
            Mock Get-AbsDeploymentPath { '/dep' }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Text = '' } }
            Remove-AbsTemplateItem $item | Should -BeTrue
            Should -Invoke Invoke-AbsRest -ParameterFilter { $Method -eq 'DELETE' -and $Path -like '*savedSearches*' } -Times 2 -Exactly
        }
    }
}

Describe 'uninstall leaves the data stack whole, as its help says (evidence 558)' {
    BeforeEach { New-TestState }
    It 'deletes the content stack and never touches the record of abstract-sentinel-data' {
        InModuleScope AbstractSentinel {
            $script:S.NonInteractive = $true
            $script:S.Settings.resourceGroup = 'rg'
            Mock Connect-AbsAzure { }
            Mock Get-AbsStack { if ($Name -eq 'abstract-sentinel-data') { [pscustomobject]@{ properties = [pscustomobject]@{ resources = @() } } } else { [pscustomobject]@{ properties = [pscustomobject]@{ resources = @([pscustomobject]@{ id = '/x/providers/Microsoft.Insights/workbooks/w' }) } } } }
            Mock Confirm-AbsChange { $true }
            Mock Invoke-AbsBusy { & $Script }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Text = '' } }
            Remove-AbsStacks | Should -BeTrue
            Should -Invoke Invoke-AbsRest -ParameterFilter { $Path -like '*deploymentStacks/abstract-sentinel-data*' } -Times 0 -Exactly
            Should -Invoke Invoke-AbsRest -ParameterFilter { $Method -eq 'DELETE' -and $Path -like '*deploymentStacks/abstract-sentinel-content-stack*' } -Times 1 -Exactly
        }
    }
    It 'with only the data stack it removes nothing and says the data stack stays' {
        InModuleScope AbstractSentinel {
            $script:S.NonInteractive = $true
            Mock Connect-AbsAzure { }
            Mock Get-AbsStack { if ($Name -eq 'abstract-sentinel-data') { [pscustomobject]@{ properties = [pscustomobject]@{ resources = @() } } } }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Text = '' } }
            Remove-AbsStacks | Should -BeTrue
            Should -Invoke Invoke-AbsRest -Times 0 -Exactly
        }
    }
}

Describe 'Discovery output follows --report-dir, not the folder the tool was started in (round 6: it landed in the repo root)' {
    BeforeEach { New-TestState }
    It 'puts a relative output folder under the report folder when one is given' {
        InModuleScope AbstractSentinel {
            $d = Join-Path ([IO.Path]::GetTempPath()) ("abs-rd-" + [guid]::NewGuid().ToString('N'))
            $script:S.ReportDir = $d
            $f = Get-AbsDiscoveryFolder
            $f | Should -BeLike "$d*"
            Test-Path -LiteralPath $f | Should -BeTrue
            Remove-Item -LiteralPath $d -Recurse -Force
        }
    }
    It 'keeps the current folder when no report folder is given' {
        InModuleScope AbstractSentinel {
            $script:S.ReportDir = ''
            $script:S.Settings.discovery.outputFolder = Join-Path ([IO.Path]::GetTempPath()) ("abs-of-" + [guid]::NewGuid().ToString('N'))
            Get-AbsDiscoveryFolder | Should -Be $script:S.Settings.discovery.outputFolder
            Remove-Item -LiteralPath $script:S.Settings.discovery.outputFolder -Recurse -Force
        }
    }
}

Describe 'the help names everything the command line accepts (round 7 review)' {
    It 'names every accepted flag in the Options or Sections block (where Round 7''s options check reads them)' {
        InModuleScope AbstractSentinel {
            $blocks = ([regex]::Match($script:Help, "\nOptions\n(.*?)\n\n", 'Singleline').Groups[1].Value) + ([regex]::Match($script:Help, "\nSections and actions\n(.*?)\n\n", 'Singleline').Groups[1].Value)
            $missing = @(@($script:ValueFlags) + @($script:SwitchFlags) | Where-Object { $blocks -notmatch ('--' + [regex]::Escape($_) + '\b') })
            $missing | Should -BeNullOrEmpty
        }
    }
    It 'names list asim and lake, the report command, and update on every section that takes it' {
        InModuleScope AbstractSentinel {
            $script:Help | Should -Match 'list\s+items \| sections \| vendors \| families \| asim \| lake'
            $script:Help | Should -Match '(?m)^  report\s{2,}the same as reports'
            foreach ($sec in 'setup', 'identity', 'workspace', 'abstract', 'discovery') {
                ($script:Help -split "`n" | Where-Object { $_ -match "^\s+$sec\s" } | Select-Object -First 1) | Should -Match '\bupdate\b' -Because "$sec takes update"
            }
        }
    }
}

Describe 'the menu with no terminal stops once, in words, instead of asking again for ever (round 6: a 22 MB log)' {
    BeforeEach { New-TestState }
    It 'the main menu ends on the first no-terminal question' {
        InModuleScope AbstractSentinel {
            $script:calls = 0
            Mock Test-AbsNoTerminal { $true }
            Mock Connect-AbsAzure { }
            Mock Show-AbsHeader { }
            Mock Show-AbsScreen { $script:calls++; if ($script:calls -gt 3) { throw [System.OperationCanceledException]::new('test guard: the menu asked again') }; Assert-AbsCanPrompt 'Main menu' }
            { Show-AbsMenu } | Should -Throw '*input is not a terminal*'
            $script:calls | Should -Be 1
        }
    }
}

Describe 'the update check reads the real manifest (round 6: it never could, -Depth 5 on a deeper manifest)' {
    BeforeEach { New-TestState }
    It 'reads the version from this build''s own manifest' {
        InModuleScope AbstractSentinel -Parameters @{ Base = $script:Base } {
            param($Base)
            Get-AbsLatest $Base | Should -Be $script:AbsVersion
        }
    }
}

Describe 'diagnose --defender signs in as the Abstract app when its client secret is at hand (round 6)' {
    BeforeAll {
        # Pester mocks only a command that exists: CI has no Microsoft.Graph module, so stand one in when it is missing.
        if (-not (Get-Command Connect-MgGraph -ErrorAction SilentlyContinue)) { function global:Connect-MgGraph { param([string[]]$Scopes, [switch]$NoWelcome) [void]$Scopes; [void]$NoWelcome } }
    }
    BeforeEach { New-TestState }
    It 'reads incidents and alerts with an app-only token and no interactive Graph sign-in' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.identity.clientId = '00000000-0000-0000-0000-00000000c1d0'
            Mock Get-AbsVaultSecret { ConvertTo-AbsSecure 'not-a-real-secret' }
            Mock Connect-MgGraph { throw 'interactive sign-in must not be used' }
            Mock Import-AbsModuleOnDemand { $true }
            Mock Invoke-RestMethod {
                if ($Uri -like 'https://login.microsoftonline.com/*') { return [pscustomobject]@{ access_token = 'tok' } }
                if ($Uri -like '*security/incidents*') { return [pscustomobject]@{ value = @([pscustomobject]@{ displayName = 'Abstract Security - Finding'; createdDateTime = '2026-12-06'; severity = 'high'; status = 'active' }) } }
                return [pscustomobject]@{ value = @([pscustomobject]@{ title = 'Abstract Security - Finding' }) }
            }
            Show-AbsDefenderIncidents | Should -BeTrue
            Should -Invoke Connect-MgGraph -Times 0 -Exactly
            Should -Invoke Invoke-RestMethod -ParameterFilter { $Uri -like 'https://login.microsoftonline.com/t/oauth2/v2.0/token' } -Times 1 -Exactly
            ($script:S.Steps | Where-Object item -EQ 'defender').detail | Should -Match '1 incidents, 1 alerts \(app-only'
        }
    }
    It 'without a client secret keeps the interactive Microsoft Graph sign-in' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsVaultSecret { $null }
            Mock Import-AbsModuleOnDemand { $true }
            Mock Connect-MgGraph { throw 'signed-in path reached' }
            Show-AbsDefenderIncidents | Should -BeFalse
            Should -Invoke Connect-MgGraph -Times 1 -Exactly
        }
    }
}

Describe 'api-connector owns no rule or endpoint; the tables stay with remove (round 9; round 7 piece 952b9293 owned its DCR)' {
    BeforeEach { New-TestState }
    It 'selects none of the per-workspace rule, an old fixed-name one, the workspace DCE, the API tables or the main rule' {
        InModuleScope AbstractSentinel {
            $rg = '/subscriptions/0/resourceGroups/rg/providers'
            $ids = @("$rg/Microsoft.Insights/dataCollectionRules/Abstract-Api-DCR-ws", "$rg/Microsoft.Insights/dataCollectionRules/Abstract-Api-DCR",
                "$rg/Microsoft.Insights/dataCollectionEndpoints/ws",
                "$rg/Microsoft.OperationalInsights/workspaces/ws/tables/AbstractInsights_CL", "$rg/Microsoft.Insights/dataCollectionRules/abstract-dcr")
            $own = Select-AbsOwned (Get-AbsItem -Id 'api-connector') $ids
            @($own).Count | Should -Be 0
        }
    }
    It 'offers the four API tables in the typed table drop' {
        InModuleScope AbstractSentinel { (Get-Command Remove-AbsTables).Definition | Should -Match 'AbstractMttx_CL' }
    }
}

Describe 'intake remove keeps the endpoint while vendor or family rules still use it (evidence 573)' {
    BeforeEach { New-TestState }
    It 'deletes the rule but keeps the DCE another rule is associated with, and succeeds' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.resourceGroup = 'rg'
            $p = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers'
            $dcr = "$p/Microsoft.Insights/dataCollectionRules/abstract-dcr"; $dce = "$p/Microsoft.Insights/dataCollectionEndpoints/abstract-dce"
            $item = [pscustomobject]@{ id = 'intake'; label = 'Data collection'; section = 'intake'; deployment = 'abstract-sentinel-intake'; kind = 'template'
                own = @([pscustomobject]@{ type = 'Microsoft.Insights/dataCollectionRules' }, [pscustomobject]@{ type = 'Microsoft.Insights/dataCollectionEndpoints' }) }
            $dep = [pscustomobject]@{ properties = [pscustomobject]@{ outputResources = @([pscustomobject]@{ id = $dcr }, [pscustomobject]@{ id = $dce }) } }
            Mock Connect-AbsAzure { }
            Mock Get-AbsTemplateStatus { [pscustomobject]@{ State = 'installed'; Deployment = $dep } }
            Mock Get-AbsArm {
                if ($Path -like '*providers/Microsoft.Insights/dataCollectionRules?*') {
                    return [pscustomobject]@{ value = @([pscustomobject]@{ id = $dcr; properties = [pscustomobject]@{ dataCollectionEndpointId = $dce } },
                            [pscustomobject]@{ id = "$p/Microsoft.Insights/dataCollectionRules/abstract-dcr-okta"; name = 'abstract-dcr-okta'; properties = [pscustomobject]@{ dataCollectionEndpointId = $dce } }) }
                }
                [pscustomobject]@{ id = 'x' }
            }
            Mock Confirm-AbsChange { $true }
            Mock Get-AbsDeploymentPath { '/dep' }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Text = '' } }
            Remove-AbsTemplateItem $item | Should -BeTrue
            Should -Invoke Invoke-AbsRest -ParameterFilter { $Method -eq 'DELETE' -and $Path -like '*dataCollectionEndpoints*' } -Times 0 -Exactly
            Should -Invoke Invoke-AbsRest -ParameterFilter { $Method -eq 'DELETE' -and $Path -like '*dataCollectionRules/abstract-dcr?*' } -Times 1 -Exactly
            Should -Invoke Invoke-AbsRest -ParameterFilter { $Method -eq 'DELETE' -and $Path -eq '/dep' } -Times 0 -Exactly
        }
    }
}

Describe 'an az call cannot hang the run (round 6: a what-if waited 15 minutes with no az process left)' {
    BeforeEach { New-TestState }
    It 'returns once az has exited, even when a child it left keeps the output pipe open' {
        InModuleScope AbstractSentinel -Parameters @{ Fx = (Join-Path $PSScriptRoot 'fixtures') } {
            param($Fx)
            $script:AzExe = Join-Path $Fx 'az-leaves-child.sh'
            $t = [Diagnostics.Stopwatch]::StartNew()
            $r = Invoke-AbsAzCli @('version') -TimeoutSec 20
            $t.Elapsed.TotalSeconds | Should -BeLessThan 15
            $r.ExitCode | Should -Be 0
            $r.Out | Should -Match '"ok"'
        }
    }
    It 'stops an az call that runs past its time, with a clear message' {
        InModuleScope AbstractSentinel -Parameters @{ Fx = (Join-Path $PSScriptRoot 'fixtures') } {
            param($Fx)
            $script:AzExe = Join-Path $Fx 'az-hangs.sh'
            $t = [Diagnostics.Stopwatch]::StartNew()
            $r = Invoke-AbsAzCli @('deployment', 'group', 'what-if') -TimeoutSec 2
            $t.Elapsed.TotalSeconds | Should -BeLessThan 20
            $r.ExitCode | Should -Be 124
            $r.Err | Should -Match 'did not finish within 2 s'
        }
    }
    It 'asks a timed-out what-if once more' {
        InModuleScope AbstractSentinel {
            $script:calls = 0
            Mock Invoke-AbsAzCli { $script:calls++; if ($script:calls -eq 1) { [pscustomobject]@{ ExitCode = 124; Out = ''; Err = 'az deployment group what-if did not finish within 600 s and was stopped.' } } else { [pscustomobject]@{ ExitCode = 0; Out = '{"changes": []}'; Err = '' } } }
            $script:S.Engine = 'cli'
            { Invoke-AbsTemplatePreview -ResourceGroup 'rg' -Name 'n' -TemplateFile 'x.json' -Parameters @{} } | Should -Not -Throw
            $script:calls | Should -Be 2
        }
    }
    AfterEach { InModuleScope AbstractSentinel { $script:AzExe = 'az' } }
}

Describe 'a reinstall soon after a remove says why Sentinel refused the rule (evidence 579, 580, 581)' {
    BeforeEach { New-TestState }
    It 'reads the failed operation and explains the recently deleted rule id in plain words' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsArm { [pscustomobject]@{ value = @([pscustomobject]@{ properties = [pscustomobject]@{ provisioningState = 'Failed'
                                statusMessage = [pscustomobject]@{ error = [pscustomobject]@{ code = 'Conflict'; message = "The rule with id '39247486-937c-5d06-bb48-49211a154781' was recently deleted. You need to allow some time before re-using the same id. Please try again later." } } } }) } }
            $h = Get-AbsDeployFailureHint '/subscriptions/0/resourceGroups/rg/providers/Microsoft.Resources/deployments/abstract-piece-rule-finding'
            $h | Should -Match 'removed a short while ago'
            $h | Should -Match 'run the same command again'
        }
    }
    It 'says nothing extra for other failures' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsArm { [pscustomobject]@{ value = @([pscustomobject]@{ properties = [pscustomobject]@{ provisioningState = 'Failed'; statusMessage = [pscustomobject]@{ error = [pscustomobject]@{ code = 'BadRequest'; message = 'other' } } } }) } }
            Get-AbsDeployFailureHint '/x' | Should -BeNullOrEmpty
        }
    }
}

Describe 'removing the abstract-destination piece deletes the Abstract configuration its deployment created (evidence 578)' {
    BeforeEach { New-TestState }
    It 'deletes a created configuration by its recorded id and keeps one it only updated' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.resourceGroup = 'rg'; $script:S.Settings.abstract.vendorAccountId = 'va'
            $dep = [pscustomobject]@{ properties = [pscustomobject]@{ outputResources = @()
                    outputs = [pscustomobject]@{ destinations = [pscustomobject]@{ value = @(
                                [pscustomobject]@{ action = 'created'; configurationId = 'newId'; name = 'abs-r6-armdest-piece' },
                                [pscustomobject]@{ action = 'updated'; configurationId = 'oldId'; name = 'someone-elses' }) } } } }
            $item = Get-AbsItem -Id 'abstract-destination'
            Mock Connect-AbsAzure { }
            Mock Get-AbsTemplateStatus { [pscustomobject]@{ State = 'installed'; Deployment = $dep } }
            Mock Get-AbsStackHeld { @() }
            Mock Get-AbsArm { $null }
            Mock Confirm-AbsChange { $true }
            Mock Get-AbsDeploymentPath { '/dep' }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Text = '' } }
            Mock Invoke-AbsAbstract { if ($Method -eq 'GET') { [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ name = 'abs-r6-armdest-piece' } } } else { [pscustomobject]@{ Status = 200 } } }
            Remove-AbsTemplateItem $item | Should -BeTrue
            Should -Invoke Invoke-AbsAbstract -ParameterFilter { $Method -eq 'DELETE' -and $Path -like '/v1/configurations/newId*' } -Times 1 -Exactly
            Should -Invoke Invoke-AbsAbstract -ParameterFilter { $Path -like '*oldId*' } -Times 0 -Exactly
        }
    }
}

Describe 'removing the API key secret says why when Key Vault refuses (evidence 587)' {
    BeforeEach { New-TestState }
    It 'names the 403 and the role it needs, and that the secret is still there' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.keyVault.name = 'kv1'; $script:S.Settings.resourceGroup = 'rg'
            Mock Get-AbsKeyStatus { [pscustomobject]@{ State = 'installed' } }
            Mock Confirm-AbsChange { $true }
            Mock Invoke-AbsRest { if ($Path -like 'https://kv1.vault.azure.net/*') { [pscustomobject]@{ Status = 403; Text = 'Forbidden' } } else { [pscustomobject]@{ Status = 405; Text = '' } } }
            Mock Write-AbsFail { }
            Remove-AbsKey | Should -BeFalse
            Should -Invoke Write-AbsFail -ParameterFilter { $Text -match '403' -and $Text -match 'Key Vault Secrets Officer' -and $Text -match 'still' } -Times 1 -Exactly
        }
    }
}
