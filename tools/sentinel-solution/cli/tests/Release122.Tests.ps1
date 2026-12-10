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

Describe 'one Abstract destination per Data Collection Rule, as the template makes them (1.2.1 made the main rule''s only)' {
    BeforeEach {
        New-TestState
        InModuleScope AbstractSentinel {
            $s = $script:S.Settings
            $s.resourceGroup = 'rg'; $s.abstract.vendorAccountId = 'v'; $s.abstract.destinationName = 'abs-r12-dest'; $s.identity.clientId = 'cid'
            $s.abstract.active = $false
            # A fake Abstract API: configurations by nanoid, with one object another user made that must never be touched.
            $script:Fake = [ordered]@{ n = 0; calls = [System.Collections.Generic.List[string]]::new()
                configs = [ordered]@{ 'other1' = [pscustomobject]@{ nanoid = 'other1'; name = 'someone-else'; integration_id = 'default.azure_sentinel_destination.0_1_1'; active = $true; parameters = [pscustomobject]@{} } } }
            Mock Connect-AbsAzure { }
            Mock Get-AbsApiKey { ConvertTo-AbsSecure 'k' }
            Mock Get-AbsVaultSecret { ConvertTo-AbsSecure 'cs' }
            Mock Confirm-AbsChange { $true }
            Mock Show-AbsPlan { }
            Mock Export-AbsSettings { }
            $dcr = { param($name, $id, $fam) [pscustomobject]@{ name = $name; tags = $(if ($fam) { [pscustomobject]@{ 'abstract-lane-family' = $fam; 'abstract-main-rule' = 'abstract-dcr' } } else { $null })
                    properties = [pscustomobject]@{ immutableId = $id; streamDeclarations = [pscustomobject]@{ 'Custom-AbstractEventLogs_CL' = @{} } } } }
            $script:Rules = @((& $dcr 'abstract-dcr' 'dcr-main' ''), (& $dcr 'abstract-dcr-cloud' 'dcr-cloud' 'cloud'), (& $dcr 'abstract-dcr-endpoint' 'dcr-endpoint' 'endpoint'),
                (& $dcr 'unrelated-dcr' 'dcr-x' ''))
            Mock Get-AbsArm {
                if ($Path -match '/dataCollectionRules\?') { return [pscustomobject]@{ value = $script:Rules } }
                if ($Path -match '/dataCollectionRules/([^?]+)\?') { $n = $Matches[1]; return ($script:Rules | Where-Object name -EQ $n | Select-Object -First 1) }
                if ($Path -match '/dataCollectionEndpoints/') { return [pscustomobject]@{ properties = [pscustomobject]@{ logsIngestion = [pscustomobject]@{ endpoint = 'https://dce' } } } }
                return $null
            }
            Mock Invoke-AbsAbstract {
                $f = $script:Fake; $f.calls.Add("$Method $Path")
                if ($Method -eq 'GET' -and $Path -like '/v2/integrations/versions/*') { return [pscustomobject]@{ Status = 200; Json = @([pscustomobject]@{ versions = @([pscustomobject]@{ integration_id = 'default.azure_sentinel_destination.0_1_1' }) }) } }
                if ($Method -eq 'GET' -and $Path -match '^/v2/configurations/\?name=([^&]+)') {
                    $n = [uri]::UnescapeDataString($Matches[1]); $items = @($f.configs.Values | Where-Object name -EQ $n)
                    return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ items = $items; page_number = 1; page_size = 100; total_count = $items.Count } }
                }
                if ($Path -match '^/v[12]/configurations/([^/?]+)') {
                    $id = $Matches[1]
                    if ($Method -eq 'GET') { if ($f.configs.Contains($id)) { return [pscustomobject]@{ Status = 200; Json = $f.configs[$id] } }; return [pscustomobject]@{ Status = 404; Json = $null } }
                    if ($Method -eq 'PATCH') { $f.configs[$id].parameters = ($Form.parameters | ConvertFrom-Json); return [pscustomobject]@{ Status = 200; Json = $f.configs[$id] } }
                    if ($Method -eq 'DELETE') { $f.configs.Remove($id); return [pscustomobject]@{ Status = 204; Json = $null } }
                }
                if ($Method -eq 'POST' -and $Path -eq '/v2/configurations/') {
                    $f.n++; $id = "new$($f.n)"
                    $f.configs[$id] = [pscustomobject]@{ nanoid = $id; name = $Form.name; integration_id = $Form.integration_id; active = $Form.active -eq 'true'; parameters = ($Form.parameters | ConvertFrom-Json) }
                    return [pscustomobject]@{ Status = 201; Json = $f.configs[$id] }
                }
                throw "unexpected $Method $Path"
            }
        }
    }
    It 'creates one per rule that exists, named as the template names them, each with its own rule id, all inactive' {
        InModuleScope AbstractSentinel {
            Install-AbsDestination | Should -BeTrue
            $mine = @($script:Fake.configs.Values | Where-Object nanoid -NE 'other1')
            ($mine.name | Sort-Object) -join ',' | Should -Be 'abs-r12-dest,abs-r12-dest-cloud,abs-r12-dest-endpoint'
            ($mine | Where-Object name -EQ 'abs-r12-dest-cloud').parameters.data_collection_rule_id | Should -Be 'dcr-cloud'
            ($mine | Where-Object name -EQ 'abs-r12-dest').parameters.data_collection_rule_id | Should -Be 'dcr-main'
            @($mine | Where-Object active).Count | Should -Be 0
            $a = $script:S.Settings.abstract
            $a.destinationId | Should -Be ($mine | Where-Object name -EQ 'abs-r12-dest').nanoid
            $a.familyDestinationIds['endpoint'] | Should -Be ($mine | Where-Object name -EQ 'abs-r12-dest-endpoint').nanoid
            @($script:Fake.calls | Where-Object { $_ -like 'POST*' }).Count | Should -Be 3
        }
    }
    It 'a second run updates the same three and creates none' {
        InModuleScope AbstractSentinel {
            Install-AbsDestination | Should -BeTrue
            $script:Fake.calls.Clear()
            Install-AbsDestination | Should -BeTrue
            @($script:Fake.calls | Where-Object { $_ -like 'POST*' }).Count | Should -Be 0
            @($script:Fake.calls | Where-Object { $_ -like 'PATCH*' }).Count | Should -Be 3
            $script:Fake.configs.Count | Should -Be 4
        }
    }
    It 'status lists every destination' {
        InModuleScope AbstractSentinel {
            Install-AbsDestination | Should -BeTrue
            $st = Get-AbsDestinationStatus
            $st.State | Should -Be 'installed'
            foreach ($n in 'abs-r12-dest ', 'abs-r12-dest-cloud', 'abs-r12-dest-endpoint') { $st.Detail | Should -BeLike "*$n*" }
        }
    }
    It 'remove deletes only what this tool recorded, by id, and leaves a same-named destination it did not make' {
        InModuleScope AbstractSentinel {
            Install-AbsDestination | Should -BeTrue
            # Someone else's destination with a family name this tool would use, never recorded here.
            $script:Fake.configs['theirs'] = [pscustomobject]@{ nanoid = 'theirs'; name = 'abs-r12-dest-syslog'; integration_id = 'default.azure_sentinel_destination.0_1_1'; active = $true; parameters = [pscustomobject]@{} }
            $script:Fake.calls.Clear()
            Remove-AbsDestination | Should -BeTrue
            @($script:Fake.calls | Where-Object { $_ -like 'DELETE*' }).Count | Should -Be 3
            ($script:Fake.configs.Keys | Sort-Object) -join ',' | Should -Be 'other1,theirs'
            $script:S.Settings.abstract.destinationId | Should -Be ''
            $script:S.Settings.abstract.familyDestinationIds.Count | Should -Be 0
        }
    }
    It 'remove refuses a recorded id whose name has changed, and deletes nothing for it' {
        InModuleScope AbstractSentinel {
            Install-AbsDestination | Should -BeTrue
            $id = $script:S.Settings.abstract.familyDestinationIds['cloud']
            $script:Fake.configs[$id].name = 'renamed-by-someone'
            Remove-AbsDestination | Should -BeFalse
            $script:Fake.configs.Contains($id) | Should -BeTrue
        }
    }
}

Describe 'destination names default to the template''s, and a destination the template made is updated, never removed' {
    BeforeEach {
        New-TestState
        InModuleScope AbstractSentinel {
            $s = $script:S.Settings
            $s.resourceGroup = 'rg'; $s.workspace.name = 'ws1'; $s.abstract.vendorAccountId = 'v'; $s.identity.clientId = 'cid'; $s.abstract.active = $false
            $script:Fake = [ordered]@{ n = 0; calls = [System.Collections.Generic.List[string]]::new(); configs = [ordered]@{} }
            Mock Connect-AbsAzure { }
            Mock Get-AbsApiKey { ConvertTo-AbsSecure 'k' }
            Mock Get-AbsVaultSecret { ConvertTo-AbsSecure 'cs' }
            Mock Confirm-AbsChange { $true }
            Mock Show-AbsPlan { }
            Mock Export-AbsSettings { }
            $dcr = { param($name, $id, $fam) [pscustomobject]@{ name = $name; tags = $(if ($fam) { [pscustomobject]@{ 'abstract-lane-family' = $fam; 'abstract-main-rule' = 'abstract-dcr' } } else { $null })
                    properties = [pscustomobject]@{ immutableId = $id; streamDeclarations = [pscustomobject]@{ 'Custom-AbstractEventLogs_CL' = @{} } } } }
            $script:Rules = @((& $dcr 'abstract-dcr' 'dcr-main' ''), (& $dcr 'abstract-dcr-cloud' 'dcr-cloud' 'cloud'), (& $dcr 'abstract-dcr-endpoint' 'dcr-endpoint' 'endpoint'))
            Mock Get-AbsArm {
                if ($Path -match '/dataCollectionRules\?') { return [pscustomobject]@{ value = $script:Rules } }
                if ($Path -match '/dataCollectionRules/([^?]+)\?') { $n = $Matches[1]; return ($script:Rules | Where-Object name -EQ $n | Select-Object -First 1) }
                if ($Path -match '/dataCollectionEndpoints/') { return [pscustomobject]@{ properties = [pscustomobject]@{ logsIngestion = [pscustomobject]@{ endpoint = 'https://dce' } } } }
                return $null
            }
            Mock Invoke-AbsAbstract {
                $f = $script:Fake; $f.calls.Add("$Method $Path")
                if ($Method -eq 'GET' -and $Path -like '/v2/integrations/versions/*') { return [pscustomobject]@{ Status = 200; Json = @([pscustomobject]@{ versions = @([pscustomobject]@{ integration_id = 'default.azure_sentinel_destination.0_1_1' }) }) } }
                if ($Method -eq 'GET' -and $Path -match '^/v2/configurations/\?name=([^&]+)') {
                    $n = [uri]::UnescapeDataString($Matches[1]); $items = @($f.configs.Values | Where-Object name -EQ $n)
                    return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ items = $items; page_number = 1; page_size = 100; total_count = $items.Count } }
                }
                if ($Path -match '^/v[12]/configurations/([^/?]+)') {
                    $id = $Matches[1]
                    if ($Method -eq 'GET') { if ($f.configs.Contains($id)) { return [pscustomobject]@{ Status = 200; Json = $f.configs[$id] } }; return [pscustomobject]@{ Status = 404; Json = $null } }
                    if ($Method -eq 'PATCH') { $f.configs[$id].parameters = ($Form.parameters | ConvertFrom-Json); return [pscustomobject]@{ Status = 200; Json = $f.configs[$id] } }
                    if ($Method -eq 'DELETE') { $f.configs.Remove($id); return [pscustomobject]@{ Status = 204; Json = $null } }
                }
                if ($Method -eq 'POST' -and $Path -eq '/v2/configurations/') {
                    $f.n++; $id = "new$($f.n)"
                    $f.configs[$id] = [pscustomobject]@{ nanoid = $id; name = $Form.name; integration_id = $Form.integration_id; active = $Form.active -eq 'true'; parameters = ($Form.parameters | ConvertFrom-Json) }
                    return [pscustomobject]@{ Status = 201; Json = $f.configs[$id] }
                }
                throw "unexpected $Method $Path"
            }
        }
    }
    It 'names them sentinel-<workspace> and sentinel-<workspace>-<family> when no name is given' {
        InModuleScope AbstractSentinel {
            (Get-AbsDestinationTargets).Name -join ',' | Should -Be 'sentinel-ws1,sentinel-ws1-cloud,sentinel-ws1-endpoint'
        }
    }
    It 'an explicit name still wins' {
        InModuleScope AbstractSentinel {
            $p = ConvertFrom-AbsArgs @('abstract', 'install', '--destination-name', 'prod-sentinel')
            Set-AbsFromFlags -Flags $p.Flags -Params @()
            (Get-AbsDestinationTargets).Name -join ',' | Should -Be 'prod-sentinel,prod-sentinel-cloud,prod-sentinel-endpoint'
        }
    }
    It 'reads 1.2.1''s default, Microsoft Sentinel, as no name, unless this tool already made a destination with it' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.abstract.destinationName = 'Microsoft Sentinel'
            Get-AbsDestinationBaseName | Should -Be 'sentinel-ws1'
            $script:S.Settings.abstract.destinationId = 'made-by-121'
            Get-AbsDestinationBaseName | Should -Be 'Microsoft Sentinel'
        }
    }
    It 'after the template made two, the installer updates those two, makes the third, and leaves one per rule' {
        InModuleScope AbstractSentinel {
            foreach ($x in @(@('tpl1', 'sentinel-ws1'), @('tpl2', 'sentinel-ws1-cloud'))) {
                $script:Fake.configs[$x[0]] = [pscustomobject]@{ nanoid = $x[0]; name = $x[1]; integration_id = 'default.azure_sentinel_destination.0_1_1'; active = $false; parameters = [pscustomobject]@{} }
            }
            Install-AbsDestination | Should -BeTrue
            ($script:Fake.configs.Values.name | Sort-Object) -join ',' | Should -Be 'sentinel-ws1,sentinel-ws1-cloud,sentinel-ws1-endpoint'
            @($script:Fake.calls | Where-Object { $_ -like 'POST*' }).Count | Should -Be 1
            $a = $script:S.Settings.abstract
            $a.destinationId | Should -Be ''
            $a.adoptedDestinationIds['main'] | Should -Be 'tpl1'
            $a.adoptedDestinationIds['cloud'] | Should -Be 'tpl2'
            $a.familyDestinationIds['endpoint'] | Should -Be 'new1'
            (Get-AbsDestinationStatus).Detail | Should -BeLike '*sentinel-ws1 (tpl1)*not made by this tool*'
        }
    }
    It 'remove deletes the one it made and keeps the two the template made' {
        InModuleScope AbstractSentinel {
            foreach ($x in @(@('tpl1', 'sentinel-ws1'), @('tpl2', 'sentinel-ws1-cloud'))) {
                $script:Fake.configs[$x[0]] = [pscustomobject]@{ nanoid = $x[0]; name = $x[1]; integration_id = 'default.azure_sentinel_destination.0_1_1'; active = $false; parameters = [pscustomobject]@{} }
            }
            Install-AbsDestination | Should -BeTrue
            Install-AbsDestination | Should -BeTrue
            $script:S.Settings.abstract.adoptedDestinationIds.Contains('endpoint') | Should -BeFalse
            $script:Fake.calls.Clear()
            Remove-AbsDestination | Should -BeTrue
            @($script:Fake.calls | Where-Object { $_ -like 'DELETE*' }) -join ',' | Should -BeLike 'DELETE /v1/configurations/new1*'
            ($script:Fake.configs.Keys | Sort-Object) -join ',' | Should -Be 'tpl1,tpl2'
        }
    }
}

Describe 'the client secret does not pile up when this account cannot read the vault (1.2.1 added one per run)' {
    BeforeEach {
        New-TestState
        InModuleScope AbstractSentinel {
            $s = $script:S.Settings
            $s.resourceGroup = 'rg'; $s.workspace.name = 'ws1'; $s.abstract.vendorAccountId = 'v'; $s.identity.clientId = 'cid'; $s.keyVault.name = 'kv'
            $s.identity.clientSecretKeyId = 'k0'   # the secret Identity made, recorded
            $script:NonInteractive = $true; $script:S.NonInteractive = $true
            $script:App = [ordered]@{ creds = [System.Collections.Generic.List[string]]::new(); n = 0; logged = [System.Collections.Generic.List[string]]::new() }
            $script:App.creds.Add('k0'); $script:App.creds.Add('someone-elses')
            Mock Connect-AbsAzure { }
            Mock Get-AbsApiKey { ConvertTo-AbsSecure 'k' }
            Mock Confirm-AbsChange { $true }
            Mock Show-AbsPlan { }
            Mock Export-AbsSettings { }
            Mock Get-AbsVaultSecret { $null }   # HTTP 403: this account may write the vault but not read it
            Mock Set-AbsVaultSecret { 'https://kv.vault.azure.net/secrets/x' }
            Mock Write-AbsLog { $script:App.logged.Add([string]$Text) }
            Mock Get-AbsApp { [pscustomobject]@{ id = 'app-obj'; appId = 'cid'; displayName = 'abs-app'; tags = @($script:TagValue) } }
            Mock Invoke-AbsRest {
                if ($Path -like '*/addPassword') { $script:App.n++; $k = "k$($script:App.n)"; $script:App.creds.Add($k); return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ keyId = $k; secretText = "SECRET-VALUE-$k" } } }
                if ($Path -like '*/removePassword') { [void]$script:App.creds.Remove([string]$Body.keyId); return [pscustomobject]@{ Status = 204; Json = $null } }
                throw "unexpected $Method $Path"
            }
            Mock Get-AbsDestinationTargets { , @([pscustomobject]@{ Family = ''; Rule = 'abstract-dcr'; Name = 'sentinel-ws1' }) }
            Mock Get-AbsDestinationFields { [ordered]@{ tenant_id = 't'; client_id = 'cid'; data_collection_endpoint = 'https://dce'; data_collection_rule_id = 'dcr'; log_stream_name = 's' } }
            $script:DestOk = $true
            Mock Invoke-AbsAbstract {
                if ($Path -like '/v2/integrations/versions/*') { return [pscustomobject]@{ Status = 200; Json = @([pscustomobject]@{ versions = @([pscustomobject]@{ integration_id = 'default.azure_sentinel_destination.0_1_1' }) }) } }
                if ($Path -like '/v2/configurations/?name=*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ items = @([pscustomobject]@{ nanoid = 'd1'; name = 'sentinel-ws1'; integration_id = 'default.azure_sentinel_destination.0_1_1'; active = $false }); page_number = 1; page_size = 100; total_count = 1 } } }
                if ($Method -eq 'PATCH') { if (-not $script:DestOk) { return [pscustomobject]@{ Status = 500; Json = $null; Text = 'no' } }; return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ nanoid = 'd1' } } }
                if ($Method -eq 'GET') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ nanoid = 'd1'; name = 'sentinel-ws1'; parameters = [pscustomobject]@{ tenant_id = 't'; client_id = 'cid'; data_collection_endpoint = 'https://dce'; data_collection_rule_id = 'dcr'; log_stream_name = 's' } } } }
                throw "unexpected $Method $Path"
            }
        }
    }
    It 'two runs leave the app with as many secrets as before, replacing the one this tool made' {
        InModuleScope AbstractSentinel {
            $before = $script:App.creds.Count
            Install-AbsDestination | Should -BeTrue
            Install-AbsDestination | Should -BeTrue
            $script:App.creds.Count | Should -Be $before
            $script:App.creds -contains 'someone-elses' | Should -BeTrue
            $script:App.creds -contains 'k0' | Should -BeFalse
            $script:S.Settings.identity.clientSecretKeyId | Should -Be 'k2'
            ($script:App.logged -join "`n") | Should -Not -Match 'SECRET-VALUE'
        }
    }
    It 'keeps the old secret when a destination could not take the new one' {
        InModuleScope AbstractSentinel {
            $script:DestOk = $false
            Install-AbsDestination | Should -BeFalse
            $script:App.creds -contains 'k0' | Should -BeTrue
        }
    }
    It 'waits out a new secret that Entra ID does not accept yet (Abstract checks it: AADSTS7000215), then goes on' {
        InModuleScope AbstractSentinel {
            Mock Start-Sleep { }
            $script:Rejects = 2
            Mock Invoke-AbsAbstract {
                if ($Path -like '/v2/integrations/versions/*') { return [pscustomobject]@{ Status = 200; Json = @([pscustomobject]@{ versions = @([pscustomobject]@{ integration_id = 'default.azure_sentinel_destination.0_1_1' }) }) } }
                if ($Path -like '/v2/configurations/?name=*') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ items = @([pscustomobject]@{ nanoid = 'd1'; name = 'sentinel-ws1'; integration_id = 'default.azure_sentinel_destination.0_1_1'; active = $false }); page_number = 1; page_size = 100; total_count = 1 } } }
                if ($Method -eq 'PATCH') { if ($script:Rejects-- -gt 0) { return [pscustomobject]@{ Status = 400; Json = $null; Text = '{"message":"HTTP None: Authentication failed: AADSTS7000215: Invalid client secret provided."}' } }; return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ nanoid = 'd1' } } }
                if ($Method -eq 'GET') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ nanoid = 'd1'; name = 'sentinel-ws1'; parameters = [pscustomobject]@{ tenant_id = 't'; client_id = 'cid'; data_collection_endpoint = 'https://dce'; data_collection_rule_id = 'dcr'; log_stream_name = 's' } } } }
                throw "unexpected $Method $Path"
            }
            Install-AbsDestination | Should -BeTrue
            $script:App.creds -contains 'k0' | Should -BeFalse
        }
    }
    It 'a run that fails keeps the replaced secret on record, and the next good run removes it as well' {
        InModuleScope AbstractSentinel {
            $before = $script:App.creds.Count
            $script:DestOk = $false
            Install-AbsDestination | Should -BeFalse
            $script:DestOk = $true
            Install-AbsDestination | Should -BeTrue
            $script:App.creds.Count | Should -Be $before
            @($script:App.creds | Where-Object { $_ -like 'k*' }).Count | Should -Be 1
        }
    }
}
