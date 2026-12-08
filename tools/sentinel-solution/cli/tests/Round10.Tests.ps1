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
