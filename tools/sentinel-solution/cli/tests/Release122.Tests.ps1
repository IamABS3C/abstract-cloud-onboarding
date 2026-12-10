#Requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '5.5.0' }
# abstract-sentinel 1.2.2: defects open after 1.2.1. Each It failed on 1.2.1.
#   pwsh -NoProfile -c "Invoke-Pester tools/sentinel-solution/cli/tests/Release122.Tests.ps1"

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

Describe 'the report''s price, reduction and keep values reach compare.py (1.2.1 had no option for them)' {
    BeforeEach { New-TestState }
    It 'takes --price-per-gb, --reduction-pct and --keep-pct and passes each to compare.py' {
        InModuleScope AbstractSentinel {
            $p = ConvertFrom-AbsArgs @('discovery', 'compare', '--price-per-gb', '5.1', '--reduction-pct', '40', '--keep-pct', '10')
            Set-AbsFromFlags -Flags $p.Flags -Params @()
            $a = Get-AbsCompareArgs -Script 'compare.py' -WorkspaceId '/w' -Out 'o'
            ($a -join ' ') | Should -Match '--price-per-gb 5\.1 --reduction-pct 40 --keep-pct 10$'
        }
    }
    It 'passes none of them when none is set, so compare.py uses the catalog''s defaults' {
        InModuleScope AbstractSentinel {
            $a = Get-AbsCompareArgs -Script 'compare.py' -WorkspaceId '/w' -Out 'o'
            ($a -join ' ') | Should -Not -Match 'price|reduction|keep'
            (Get-AbsModelValues).PricePerGB | Should -Be '4.3'
        }
    }
    It 'uses the same values in the assessment queries (menu and command alike read the settings)' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.discovery.pricePerGb = '7.25'
            Resolve-AbsPlaceholder -Text "todouble('{PricePerGB}') {KeepPct}" -Workspace ([pscustomobject]@{ id = '/w' }) | Should -Be "todouble('7.25') 20"
        }
    }
    It 'refuses a value that is not a plain number in range (it is written into the queries)' {
        InModuleScope AbstractSentinel {
            foreach ($bad in @("4.3')", 'abc', '101')) {
                $p = ConvertFrom-AbsArgs @('discovery', 'compare', '--reduction-pct', $bad)
                { Set-AbsFromFlags -Flags $p.Flags -Params @() } | Should -Throw '*number from 0 to 100*'
            }
        }
    }
}
