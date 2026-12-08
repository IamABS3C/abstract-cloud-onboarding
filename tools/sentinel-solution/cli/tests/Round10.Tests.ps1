#Requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '5.5.0' }
# Round 10 (abstract-sentinel 1.2.0): defects found while the guides were retaken on 1.1.0. Each It failed on 1.1.0.
#   pwsh -NoProfile -c "Invoke-Pester tools/sentinel-solution/cli/tests/Round10.Tests.ps1"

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

Describe 'items with an update are named, not the array indexer (1.1.0 printed System.Object IList.Item(int index))' {
    BeforeEach { New-TestState }
    It 'names each item in the message and in the command it suggests' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsVersions { , @([pscustomobject]@{ item = 'content'; installed = 'older'; latest = 't'; state = 'update available' },
                    [pscustomobject]@{ item = 'rule-finding'; installed = 'older'; latest = 't'; state = 'update available' }) }
            Mock Write-AbsTable { }
            $said = [System.Collections.Generic.List[string]]::new()
            Mock Write-AbsCheck { $said.Add($Text) }
            $old = @(Show-AbsVersions)
            ($said -join "`n") | Should -Match 'deploy --items content,rule-finding'
            ($said -join "`n") | Should -Not -Match 'IList'
        }
    }
    It 'leaves no member read of .item on a collection anywhere in the module' {
        $psm1 = Get-Content -Raw (Join-Path $script:Base '_cli/abstract-sentinel/AbstractSentinel.psm1')
        [regex]::Matches($psm1, '@\(\$\w+\.(item|Item|Count|Length|Rank)\)').Count | Should -Be 0
    }
}

Describe 'the destination values sheet is in menu 8 (it was a command only: abstract fields)' {
    BeforeEach { New-TestState }
    It 'is an item of the abstract section that runs the sheet' {
        InModuleScope AbstractSentinel {
            $i = Get-AbsItem -Id 'destination-fields'
            $i | Should -Not -BeNullOrEmpty
            $i.section | Should -Be 'abstract'
            $i.kind | Should -Be 'action'
            Mock Export-AbsDestinationSheet { $true }
            Invoke-AbsItem -Item $i -Action 'run' | Should -BeTrue
            Should -Invoke Export-AbsDestinationSheet -Times 1
        }
    }
}

Describe 'the comparison report runs from the installed files, never from a checkout' {
    BeforeEach { New-TestState }
    It 'copies every report file, checked against the manifest, into one folder' {
        InModuleScope AbstractSentinel {
            $env:ABSTRACT_SENTINEL_HOME = Join-Path ([IO.Path]::GetTempPath()) ('abs-r10-' + [guid]::NewGuid().ToString('n'))
            try {
                $d = Get-AbsCompareFolder
                foreach ($n in @($script:S.Manifest.compare.files) + 'assessment.json') { Test-Path -LiteralPath (Join-Path $d $n) | Should -BeTrue }
                (Get-AbsSha256 (Join-Path $d 'compare.py')) | Should -Be (@($script:S.Manifest.files) | Where-Object path -EQ 'compare.py').sha256
            } finally { Remove-Item -LiteralPath $env:ABSTRACT_SENTINEL_HOME -Recurse -Force -ErrorAction SilentlyContinue; Remove-Item Env:ABSTRACT_SENTINEL_HOME }
        }
    }
    It 'without Python, says how to get it and still saves the assessment query results' {
        InModuleScope AbstractSentinel {
            Mock Connect-AbsAzure { }
            Mock Get-AbsWorkspace { [pscustomobject]@{ id = '/x/workspaces/w'; name = 'w' } }
            Mock Test-AbsCommand { $true }
            Mock Get-AbsPython { '' }
            Mock Invoke-AbsAssessment { $true }
            $said = [System.Collections.Generic.List[string]]::new()
            Mock Write-AbsCheck { $said.Add($Text) }
            Invoke-AbsCompare | Should -BeFalse
            Should -Invoke Invoke-AbsAssessment -Times 1
            ($said -join ' ') | Should -Match 'Python 3\.9 or later'
            ($said -join ' ') | Should -Match 'python\.org|apt install python3|winget'
        }
    }
}

Describe 'versions reads a full deployment''s content record as the content it is (1.1.0 said "older, update available")' {
    BeforeEach { New-TestState }
    It 'is installed when the record is the content module of a full deployment of the current template' {
        # Measured on the lab (round 10, group abs-r10-v120n): a plain az deployment group create of the solution template
        # leaves a nested record named abstract-sentinel-content whose templateHash is the inner content template's hash,
        # 7482368297661629945, not the full template's, 5112935762047764029.
        InModuleScope AbstractSentinel {
            $item = Get-AbsItem -Id 'content'
            $script:S.Settings.resourceGroup = 'rg'
            Mock Get-AbsStack { $null }
            Mock Get-AbsArm { [pscustomobject]@{ name = 'abstract-sentinel-content'; properties = [pscustomobject]@{ provisioningState = 'Succeeded'; timestamp = '2026-12-08T05:00:00Z'; templateHash = 'INNER' } } }
            Mock Get-AbsTemplateHash { 'FULL' }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ templateHash = $(if ($Body -is [string] -and $Body.Contains('"$schema"') -and -not $Body.Contains('abstract-sentinel-content')) { 'INNER' } else { 'OTHER' }) } } }
            $st = Get-AbsTemplateStatus $item
            $st.State | Should -Be 'installed'
            $st.Detail | Should -Match 'full deployment'
        }
    }
    It 'still says update available when neither the full nor the nested template matches' {
        InModuleScope AbstractSentinel {
            $item = Get-AbsItem -Id 'content'
            $script:S.Settings.resourceGroup = 'rg'
            Mock Get-AbsStack { $null }
            Mock Get-AbsArm { [pscustomobject]@{ name = 'abstract-sentinel-content'; properties = [pscustomobject]@{ provisioningState = 'Succeeded'; timestamp = '2026-12-08T05:00:00Z'; templateHash = 'OLD' } } }
            Mock Get-AbsTemplateHash { 'FULL' }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ templateHash = 'INNER' } } }
            (Get-AbsTemplateStatus $item).State | Should -Be 'update available'
        }
    }
}

Describe 'menu V names the items it offers to update (the guides agent, on 1.2.0 at 51f90d60: "Error formatting a string ... offset 61")' {
    BeforeEach { New-TestState }
    It 'asks about the items by name and updates those items' {
        InModuleScope AbstractSentinel {
            Mock Connect-AbsAzure { }
            Mock Show-AbsVersions { return , @([pscustomobject]@{ item = 'content'; state = 'update available' }, [pscustomobject]@{ item = 'rule-finding'; state = 'update available' }) }
            $asked = [System.Collections.Generic.List[string]]::new()
            Mock Read-AbsYesNo { $asked.Add($Question); $true }
            $got = [System.Collections.Generic.List[string]]::new()
            Mock Invoke-AbsItems { foreach ($i in $Items) { $got.Add($i.id) }; $true }
            Invoke-AbsVersionsMenu
            $asked[0] | Should -Be 'Update these items now (content, rule-finding)'
            ($got -join ',') | Should -Be 'content,rule-finding'
        }
    }
    It 'asks a yes or no question whose text holds braces' {
        InModuleScope AbstractSentinel {
            $script:S.Input = [System.Collections.Generic.Queue[string]]::new(); $script:S.Input.Enqueue('y')
            Read-AbsYesNo 'Update {this} now' $false | Should -BeTrue
        }
    }
}

Describe 'menu Z (remove items) lists the installed items by name, not the array (same defect as menu V)' {
    BeforeEach { New-TestState }
    It 'returns one row per item, without the content package' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsVersions { return , @([pscustomobject]@{ item = 'content'; installed = 'x' }, [pscustomobject]@{ item = 'content package'; installed = 'y' },
                    [pscustomobject]@{ item = 'rule-finding'; installed = 'z' }) }
            $rows = @(Get-AbsInstalledItemRows)
            ($rows | ForEach-Object item) -join ',' | Should -Be 'content,rule-finding'
        }
    }
}
