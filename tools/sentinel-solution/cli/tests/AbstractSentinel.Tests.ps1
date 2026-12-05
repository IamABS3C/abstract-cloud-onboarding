#Requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '5.5.0' }
# Unit tests for the abstract-sentinel module (templates/azure/_cli/abstract-sentinel, built by build_cli.py).
# Nothing here reaches Azure or Abstract: the network functions are replaced with Pester mocks.
#   pwsh -NoProfile -c "Invoke-Pester tools/sentinel-solution/cli/tests"

BeforeAll {
    $script:Repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
    $script:Base = Join-Path $script:Repo 'templates/azure'
    Import-Module (Join-Path $script:Base '_cli/abstract-sentinel/AbstractSentinel.psd1') -Force
    $env:NO_COLOR = '1'
}

Describe 'secrets never reach a log, record or report' {
    BeforeEach {
        InModuleScope AbstractSentinel {
            $script:S = New-AbsState
        }
    }
    It 'redacts a registered secret in raw, JSON-escaped and URL-encoded form (positive control: a planted fake secret)' {
        InModuleScope AbstractSentinel {
            $fake = 'FAKE-s3cr3t"value/with+chars=='
            [void](ConvertTo-AbsSecure $fake)
            $text = "raw $fake json $(($fake | ConvertTo-Json).Trim('`"')) url $([uri]::EscapeDataString($fake))"
            $out = Protect-AbsText $text
            $out | Should -Not -Match ([regex]::Escape('s3cr3t'))
            ([regex]::Matches($out, '\*\*\*')).Count | Should -Be 3
        }
    }
    It 'redacts bearer tokens, JWTs and secret-shaped JSON values it was never told about' {
        InModuleScope AbstractSentinel {
            $jwt = 'eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlc2lnbmF0dXJl'
            $out = Protect-AbsText "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123 token $jwt {`"client_secret`":`"hunter2hunter2`",`"key_value`":`"x`"}"
            $out | Should -Not -Match 'abcdefghijklmnop'
            $out | Should -Not -Match 'eyJhbGci'
            $out | Should -Not -Match 'hunter2'
        }
    }
    It 'writes the log, JSON record and HTML report without the planted secret' {
        InModuleScope AbstractSentinel {
            $dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-test-' + [guid]::NewGuid().ToString('n'))
            $script:S.ReportDir = $dir
            $script:S.Settings = New-AbsSettings
            Start-AbsRunLog
            $fake = 'PLANTED-' + [guid]::NewGuid().ToString('n')
            [void](ConvertTo-AbsSecure $fake)
            Write-AbsLog "calling with key $fake"
            Add-AbsStep -Section 'abstract' -Item 'destination' -Action 'install' -Result 'failed' -Detail "server said $fake"
            $rep = Complete-AbsRun
            foreach ($f in $rep.Json, $rep.Html, $rep.Log) { (Get-Content -LiteralPath $f -Raw) | Should -Not -Match $fake }
            (Get-Content -LiteralPath $rep.Log -Raw) | Should -Match 'calling with key \*\*\*'
            (Get-Content -LiteralPath $rep.Html -Raw) | Should -Match 'ABSTRACT'
            Remove-Item -LiteralPath $dir -Recurse -Force
        }
    }
}

Describe 'settings hold no secret' {
    BeforeAll { InModuleScope AbstractSentinel { $script:S = New-AbsState } }
    It 'refuses a settings file with a secret in it' {
        InModuleScope AbstractSentinel {
            $p = Join-Path ([IO.Path]::GetTempPath()) "abs-set-$([guid]::NewGuid().ToString('n')).json"
            $s = New-AbsSettings; $s.abstract['apiKey'] = 'abc123456789'
            ($s | ConvertTo-Json -Depth 10) | Set-Content -LiteralPath $p
            { Import-AbsSettings $p } | Should -Throw '*holds a secret*'
            { Export-AbsSettings -Settings $s -Path $p } | Should -Throw '*hold a secret*'
            Remove-Item -LiteralPath $p
        }
    }
    It 'round-trips a settings file and fills what an older file leaves out' {
        InModuleScope AbstractSentinel {
            $p = Join-Path ([IO.Path]::GetTempPath()) "abs-set-$([guid]::NewGuid().ToString('n')).json"
            '{"resourceGroup":"rg1","intake":{"vendors":["okta"]}}' | Set-Content -LiteralPath $p
            $s = Import-AbsSettings $p
            $s.resourceGroup | Should -Be 'rg1'
            @($s.intake.vendors) | Should -Be @('okta')
            $s.intake.dataCollectionRuleName | Should -Be 'abstract-dcr'
            Export-AbsSettings -Settings $s -Path $p
            (Import-AbsSettings $p).keyVault.apiKeySecretName | Should -Be 'abstract-api-key'
            Remove-Item -LiteralPath $p
        }
    }
    It 'exports ARM parameters without secure values and imports them back, ignoring a secret in the file' {
        InModuleScope AbstractSentinel {
            $s = New-AbsSettings
            $s.workspace.name = 'ws1'; $s.intake.vendors = @('okta', 'csl-cef'); $s.intake.asim = @('Dns'); $s.intake.storeOnce = $true
            $s.content.choice = 'dataplane'; $s.abstract.vendorAccountId = 'va1'
            $p = Join-Path ([IO.Path]::GetTempPath()) "abs-arm-$([guid]::NewGuid().ToString('n')).json"
            $doc = Export-AbsArmParameters -Settings $s -Path $p
            $doc.parameters.Keys | Should -Not -Contain 'abstractApiKey'
            $doc.parameters.deployContent.value | Should -BeFalse
            $j = Get-Content $p -Raw | ConvertFrom-Json -Depth 20
            $j.parameters | Add-Member -NotePropertyName abstractApiKey -NotePropertyValue @{ value = 'should-be-ignored' }
            ($j | ConvertTo-Json -Depth 20) | Set-Content $p
            $r = Import-AbsArmParameters -Settings (New-AbsSettings) -Path $p
            $r.IgnoredSecrets | Should -Be @('abstractApiKey')
            $r.Settings.workspace.name | Should -Be 'ws1'
            @($r.Settings.intake.vendors) | Should -Be @('okta', 'csl-cef')
            @($r.Settings.intake.asim) | Should -Be @('Dns')
            $r.Settings.content.choice | Should -Be 'dataplane'
            ($r.Settings | ConvertTo-Json -Depth 20) | Should -Not -Match 'should-be-ignored'
            Remove-Item $p
        }
    }
}

Describe 'command line' {
    It 'reads GNU options, inline values, repeated lists and PowerShell-style switches' {
        InModuleScope AbstractSentinel {
            $p = ConvertFrom-AbsArgs @('deploy', '--items', 'rules', '--items=workbook', '-Yes', '--engine=az', '--param', 'rule-finding.enableRule=true', '--what-if')
            $p.Command | Should -Be 'deploy'
            $p.Flags.items | Should -Be 'rules,workbook'
            $p.Flags.yes | Should -BeTrue
            $p.Flags.engine | Should -Be 'az'
            $p.Flags['what-if'] | Should -BeTrue
            $p.Params | Should -Be @('rule-finding.enableRule=true')
            { ConvertFrom-AbsArgs @('--nope') } | Should -Throw '*Unknown option --nope*'
        }
    }
    It 'turns every action of the old menus into a command of this tool' {
        InModuleScope AbstractSentinel {
            $sentinel = @('prereqs', 'workspace', 'deploy', 'piece', 'settings', 'check', 'update', 'remove', 'discovery')
            $discovery = @('prereqs', 'inventory', 'workbook', 'export', 'cleanup')
            $n = 0
            foreach ($a in $sentinel) { $x = Convert-AbsLegacy (ConvertFrom-AbsArgs @('--action', $a, '--piece', 'rule-finding')) 'sentinel'; $x.Command | Should -Not -BeNullOrEmpty; $n++ }
            foreach ($a in $discovery) { $x = Convert-AbsLegacy (ConvertFrom-AbsArgs @('--action', $a)) 'discovery'; $x.Command | Should -Not -BeNullOrEmpty; $n++ }
            $n | Should -Be 14
            (Convert-AbsLegacy (ConvertFrom-AbsArgs @('--action', 'inventory', '--run-in', 'azure')) 'discovery').Flags.items | Should -Be 'discovery-azure'
            (Convert-AbsLegacy (ConvertFrom-AbsArgs @('--action', 'piece', '--piece', 'workbook')) 'sentinel').Flags.items | Should -Be 'workbook'
            (Convert-AbsLegacy (ConvertFrom-AbsArgs @('--list', 'pieces')) 'sentinel').Command | Should -Be 'list'
        }
    }
    It 'prints help and the version without signing in' {
        $out = & (Get-Process -Id $PID).Path -NoProfile -c "Import-Module '$($script:Base)/_cli/abstract-sentinel/AbstractSentinel.psd1'; Invoke-AbstractSentinel -PassThru -Arguments @('help'); Invoke-AbstractSentinel -PassThru -Arguments @('version')"
        ($out -join "`n") | Should -Match 'abstract-sentinel deploy --items rules,workbook'
        ($out -join "`n") | Should -Match 'abstract-sentinel 1\.'
    }
}

Describe 'catalog' {
    BeforeEach {
        InModuleScope AbstractSentinel -Parameters @{ Base = $script:Base } {
            param($Base)
            $script:S = New-AbsState
            $script:S.Settings = New-AbsSettings
            [void](Import-AbsManifest $Base)
        }
    }
    It 'reads every template of the manifest with a matching sha256' {
        InModuleScope AbstractSentinel {
            foreach ($i in (Get-AbsItem | Where-Object kind -EQ 'template')) { Test-Path (Get-AbsTemplateFile $i) | Should -BeTrue }
        }
    }
    It 'refuses a template whose bytes do not match the manifest' {
        InModuleScope AbstractSentinel {
            $i = Get-AbsItem -Id 'rule-finding'
            $bad = [pscustomobject]@{ template = $i.template; sha256 = ('0' * 64) }
            { Get-AbsTemplateFile $bad } | Should -Throw '*does not match the manifest*'
        }
    }
    It 'resolves aliases: rules, hunting, and vendors from the settings' {
        InModuleScope AbstractSentinel {
            @(Resolve-AbsItemList @('rules')).Count | Should -Be 6
            @(Resolve-AbsItemList @('hunting')).Count | Should -Be 4
            $script:S.Settings.intake.vendors = @('okta', 'aws-cloudtrail')
            @(Resolve-AbsItemList @('vendors') | ForEach-Object id) | Should -Be @('vendor-okta', 'vendor-aws-cloudtrail')
            { Resolve-AbsItemList @('no-such-thing') } | Should -Throw '*Unknown item*'
        }
    }
    It 'knows the type of a workspace-nested resource' {
        InModuleScope AbstractSentinel {
            Get-AbsResourceType '/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/workspaces/w/providers/Microsoft.SecurityInsights/alertRules/x' | Should -Be 'Microsoft.SecurityInsights/alertRules'
            Get-AbsResourceType '/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/workspaces/w/savedSearches/ASim_AbstractEvent' | Should -Be 'Microsoft.OperationalInsights/workspaces/savedSearches'
        }
    }
    It 'removes what a piece owns and keeps what it shares, in delete order' {
        InModuleScope AbstractSentinel {
            $ws = '/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/workspaces/w'
            $ids = @("$ws/savedSearches/ASim_AbstractEvent", "$ws/providers/Microsoft.SecurityInsights/metadata/Parser-1", '/subscriptions/s/resourceGroups/r/providers/Microsoft.Insights/workbooks/abc',
                "$ws/providers/Microsoft.SecurityInsights/metadata/Workbook-2")
            $own = Select-AbsOwned (Get-AbsItem -Id 'workbook') $ids
            $own | Should -Not -Contain "$ws/savedSearches/ASim_AbstractEvent"
            $own | Should -Not -Contain "$ws/providers/Microsoft.SecurityInsights/metadata/Parser-1"
            $own[0] | Should -BeLike '*metadata/Workbook-2'
            $own[1] | Should -BeLike '*workbooks/abc'
        }
    }
    It 'parses the assessment queries' {
        InModuleScope AbstractSentinel {
            $q = Get-AbsAssessmentQuery
            @($q).Count | Should -BeGreaterThan 10
            @($q | Where-Object { -not $_.Query }).Count | Should -Be 0
            @($q | Where-Object Engine -EQ 'la').Count | Should -BeGreaterThan 5
        }
    }
    It 'fills the catalog placeholders from the workspace and the settings' {
        InModuleScope AbstractSentinel {
            $script:S.Account = [pscustomobject]@{ SubscriptionId = 'sub1' }
            $script:S.InMemory['assessment-defaults'] = [pscustomobject]@{ PricePerGB = '4.3'; ReductionPct = '30'; KeepPct = '20' }
            $w = [pscustomobject]@{ id = '/subscriptions/sub1/resourceGroups/r/providers/Microsoft.OperationalInsights/workspaces/w' }
            $t = Resolve-AbsPlaceholder 'Usage | where TimeGenerated {TimeRange} and StartTime between ({TimeRange:start} .. {TimeRange:end}) | extend p={PricePerGB} | extend ws="{Workspace}" sub="{Subscription}"' $w
            $t | Should -Be 'Usage | where TimeGenerated > ago(30d) and StartTime between (ago(30d) .. now()) | extend p=4.3 | extend ws="/subscriptions/sub1/resourceGroups/r/providers/Microsoft.OperationalInsights/workspaces/w" sub="/subscriptions/sub1"'
        }
    }
}

Describe 'parameters for each item come from the settings' {
    BeforeEach {
        InModuleScope AbstractSentinel -Parameters @{ Base = $script:Base } {
            param($Base)
            $script:S = New-AbsState; $script:S.NonInteractive = $true
            $script:S.Settings = New-AbsSettings
            $script:S.Settings.resourceGroup = 'rg1'; $script:S.Settings.workspace.name = 'ws1'; $script:S.Settings.intake.vendors = @('okta')
            $script:S.Account = [pscustomobject]@{ User = 'u'; SubscriptionId = '00000000-0000-0000-0000-000000000000'; SubscriptionName = 'sub'; TenantId = 't' }
            [void](Import-AbsManifest $Base)
            Mock Get-AbsWorkspace { [pscustomobject]@{ location = 'eastus'; name = 'ws1' } }
        }
    }
    It 'fills a rule piece: workspace, region, vendors, installed off' {
        InModuleScope AbstractSentinel {
            $p = Get-AbsItemParameters (Get-AbsItem -Id 'rule-finding')
            $p.workspace | Should -Be 'ws1'; $p.location | Should -Be 'eastus'; $p.enableRule | Should -BeFalse
            @($p.parserNativeVendors) | Should -Be @('okta')
        }
    }
    It 'gives a playbook piece the key URI only when its vault allows template deployment and holds the secret' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.keyVault.name = 'kv1'
            $uri = 'https://kv1.vault.azure.net/secrets/abstract-api-key'
            Mock Get-AbsArm { if ($Path -like '*/secrets/*') { [pscustomobject]@{ name = 'abstract-api-key' } } else { [pscustomobject]@{ name = 'kv1'; properties = [pscustomobject]@{ enabledForTemplateDeployment = $true } } } }
            (Get-AbsItemParameters (Get-AbsItem -Id 'playbook-enrich')).keyVaultSecretUri | Should -Be $uri
            Mock Get-AbsArm { if ($Path -like '*/secrets/*') { $null } else { [pscustomobject]@{ name = 'kv1'; properties = [pscustomobject]@{ enabledForTemplateDeployment = $true } } } }
            (Get-AbsItemParameters (Get-AbsItem -Id 'playbook-enrich')).ContainsKey('keyVaultSecretUri') | Should -BeFalse
            Mock Get-AbsArm { if ($Path -like '*/secrets/*') { [pscustomobject]@{ name = 'abstract-api-key' } } else { [pscustomobject]@{ name = 'kv1'; properties = [pscustomobject]@{ enabledForTemplateDeployment = $false } } } }
            (Get-AbsItemParameters (Get-AbsItem -Id 'playbook-enrich')).ContainsKey('keyVaultSecretUri') | Should -BeFalse
            Mock Get-AbsArm { $null }
            $p = Get-AbsItemParameters (Get-AbsItem -Id 'playbook-enrich')
            $p.ContainsKey('keyVaultSecretUri') | Should -BeFalse
            $p.ContainsKey('grantPlaybookRoles') | Should -BeFalse   # the piece's default (true) applies; nothing is asked
        }
    }
    It 'maps the three full-template items to their choice' {
        InModuleScope AbstractSentinel {
            $i = Get-AbsItemParameters (Get-AbsItem -Id 'intake'); $i.deployDataPlane | Should -BeTrue; $i.deployContent | Should -BeFalse; @($i.nativeVendors) | Should -Be @('okta')
            $c = Get-AbsItemParameters (Get-AbsItem -Id 'content'); $c.deployDataPlane | Should -BeFalse; $c.deployContent | Should -BeTrue; $c.deployPlaybooks | Should -BeFalse
            $a = Get-AbsItemParameters (Get-AbsItem -Id 'solution'); $a.deployDataPlane | Should -BeTrue; $a.deployContent | Should -BeTrue; $a.createWorkspace | Should -BeFalse
        }
    }
    It 'carries the old Discovery options to the in-Azure run: days, subscription reader, workspace group' {
        InModuleScope AbstractSentinel {
            Set-AbsFromFlags -Flags @{ days = '14'; 'subscription-reader' = 'no'; 'workspace-group' = 'rg-ws' } -Params @()
            $p = Get-AbsItemParameters (Get-AbsItem -Id 'discovery-azure')
            $p.days | Should -Be 14; $p.assignSubscriptionReader | Should -BeFalse; $p.workspaceResourceGroup | Should -Be 'rg-ws'; $p.workspaceName | Should -Be 'ws1'
        }
    }
    It 'stops a non-interactive run that lacks a required value, naming where to set it' {
        InModuleScope AbstractSentinel {
            $script:S.Settings.abstract.vendorAccountId = ''
            { Get-AbsItemParameters (Get-AbsItem -Id 'abstract-destination') } | Should -Throw '*pieceParameters.abstract-destination*'
        }
    }
}

Describe 'removal order' {
    It 'removes what uses a thing before the thing, whatever order the items are named in' {
        InModuleScope AbstractSentinel -Parameters @{ Base = $script:Base } {
            param($Base)
            $script:S = New-AbsState; $script:S.Settings = New-AbsSettings; [void](Import-AbsManifest $Base)
            $script:order = @()
            Mock Invoke-AbsItem { $script:order += $Item.id; $true }
            $items = Resolve-AbsItemList @('resource-group', 'playbook-connector', 'workspace', 'parser', 'playbook-enrich', 'rule-finding', 'automation-rules', 'keyvault')
            [void](Invoke-AbsItems -Items $items -Action 'remove')
            $script:order | Should -Be @('automation-rules', 'playbook-enrich', 'playbook-connector', 'rule-finding', 'parser', 'keyvault', 'workspace', 'resource-group')
        }
    }
}

Describe 'changes are previewed and confirmed' {
    BeforeEach { InModuleScope AbstractSentinel { $script:S = New-AbsState } }
    It 'stops at the preview with --what-if' { InModuleScope AbstractSentinel { $script:S.WhatIf = $true; Confirm-AbsChange 'x' | Should -BeFalse } }
    It 'goes ahead with --yes' { InModuleScope AbstractSentinel { $script:S.Yes = $true; Confirm-AbsChange 'x' | Should -BeTrue } }
    It 'stops a non-interactive run without --yes (exit code 5)' {
        InModuleScope AbstractSentinel { $script:S.NonInteractive = $true; { Confirm-AbsChange 'x' } | Should -Throw -ExceptionType ([System.OperationCanceledException]); $script:S.ExitCode | Should -Be 5 }
    }
}

Describe 'engines deploy the same template file' {
    BeforeEach {
        InModuleScope AbstractSentinel -Parameters @{ Base = $script:Base } {
            param($Base)
            $script:S = New-AbsState; $script:S.Engine = 'cli'
            [void](Import-AbsManifest $Base)
        }
    }
    It 'Azure CLI: passes parameters through a private file that holds the secure value and is deleted; never on the command line' {
        InModuleScope AbstractSentinel {
            $script:seen = @()
            Mock Invoke-AbsAzCli {
                $script:seen += , $Arguments
                $pf = ($Arguments | Where-Object { $_ -like '@*' }).Substring(1)
                $script:fileText = Get-Content -LiteralPath $pf -Raw
                if (-not $IsWindows) { $script:mode = (& stat -f '%Lp' $pf 2>$null); if (-not $script:mode) { $script:mode = (& stat -c '%a' $pf) } }
                $script:pf = $pf
                [pscustomobject]@{ ExitCode = 0; Out = '{"status":"Succeeded","changes":[{"changeType":"Create","resourceId":"/x/y"}]}'; Err = '' }
            }
            $tpl = Get-AbsTemplateFile (Get-AbsItem -Id 'rule-finding')
            $sec = ConvertTo-AbsSecure 'TOPSECRET-123456'
            $c = Invoke-AbsTemplatePreview -ResourceGroup 'rg' -Name 'n' -TemplateFile $tpl -Parameters @{ workspace = 'ws'; abstractApiKey = $sec }
            $c[0].ChangeType | Should -Be 'Create'
            ($script:seen | ForEach-Object { $_ -join ' ' }) -join ' ' | Should -Not -Match 'TOPSECRET'
            ($script:seen[0] -join ' ') | Should -Match ([regex]::Escape("--template-file $tpl"))
            $script:fileText | Should -Match 'TOPSECRET'
            Test-Path -LiteralPath $script:pf | Should -BeFalse
            if (-not $IsWindows) { $script:mode | Should -Be '600' }
        }
    }
    It 'Az PowerShell: hands the same file and the SecureString to the Az cmdlet' {
        InModuleScope AbstractSentinel {
            $script:S.Engine = 'az'
            Mock Import-AbsAzModule {}
            function Get-AzResourceGroupDeploymentWhatIfResult { param($ResourceGroupName, $Name, $TemplateFile, $TemplateParameterObject) $script:azArgs = @{ File = $TemplateFile; P = $TemplateParameterObject }; [pscustomobject]@{ Error = $null; Changes = @([pscustomobject]@{ ChangeType = 'Modify'; FullyQualifiedResourceId = '/a/b' }) } }
            $tpl = Get-AbsTemplateFile (Get-AbsItem -Id 'rule-finding')
            $c = Invoke-AbsTemplatePreview -ResourceGroup 'rg' -Name 'n' -TemplateFile $tpl -Parameters @{ workspace = 'ws'; abstractApiKey = (ConvertTo-AbsSecure 'TOPSECRET-123456') }
            $c[0].ChangeType | Should -Be 'Modify'
            $script:azArgs.File | Should -Be $tpl
            $script:azArgs.P.abstractApiKey | Should -BeOfType ([securestring])
        }
    }
}

Describe 'one command, end to end, with Azure replaced' {
    It 'previews a rule piece with --what-if, changes nothing, and writes the three report files' {
        $dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-e2e-' + [guid]::NewGuid().ToString('n'))
        $set = Join-Path $dir 'settings.json'
        New-Item -ItemType Directory -Path $dir | Out-Null
        '{"resourceGroup":"rg-test","workspace":{"name":"ws-test"},"subscriptionId":"00000000-0000-0000-0000-000000000000"}' | Set-Content $set
        InModuleScope AbstractSentinel {
            Mock Get-AbsAccount { [pscustomobject]@{ User = 'tester'; SubscriptionId = '00000000-0000-0000-0000-000000000000'; SubscriptionName = 'test'; TenantId = 't' } }
            Mock Invoke-AbsRest {
                if ($Path -match 'resourceGroups/rg-test\?') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ location = 'eastus' }; Text = '{}'; Headers = @{} } }
                if ($Path -match 'workspaces/ws-test\?') { return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ location = 'eastus'; name = 'ws-test' }; Text = '{}'; Headers = @{} } }
                return [pscustomobject]@{ Status = 404; Json = $null; Text = ''; Headers = @{} }
            }
            Mock Invoke-AbsTemplatePreview { @([pscustomobject]@{ ChangeType = 'Create'; ResourceId = '/subscriptions/x/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/ws-test/providers/Microsoft.SecurityInsights/alertRules/a' }) }
            Mock Invoke-AbsTemplateDeploy { throw 'must not deploy under --what-if' }
        }
        $code = Invoke-AbstractSentinel -PassThru -Arguments @('deploy', '--items', 'rule-finding', '--what-if', '--non-interactive', '--no-update-check', '--settings', $set, '--report-dir', $dir, '--base', $script:Base)
        $code | Should -Be 0
        $json = Get-ChildItem $dir -Filter 'abstract-sentinel-*.json' | Select-Object -First 1
        $rec = Get-Content $json.FullName -Raw | ConvertFrom-Json -Depth 30
        $rec.whatIf | Should -BeTrue
        ($rec.steps | Where-Object item -EQ 'rule-finding').result | Should -Be 'preview'
        @(Get-ChildItem $dir -Filter 'abstract-sentinel-*.html').Count | Should -Be 1
        @(Get-ChildItem $dir -Filter 'abstract-sentinel-*.log').Count | Should -Be 1
        Remove-Item $dir -Recurse -Force
    }
    It 'stops with exit code 5 when a change is needed and --yes is missing' {
        $dir = Join-Path ([IO.Path]::GetTempPath()) ('abs-e2e-' + [guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Path $dir | Out-Null
        $set = Join-Path $dir 'settings.json'
        '{"resourceGroup":"rg-new","workspace":{"name":"ws"},"subscriptionId":"00000000-0000-0000-0000-000000000000"}' | Set-Content $set
        InModuleScope AbstractSentinel {
            Mock Get-AbsAccount { [pscustomobject]@{ User = 'tester'; SubscriptionId = '00000000-0000-0000-0000-000000000000'; SubscriptionName = 'test'; TenantId = 't' } }
            Mock Invoke-AbsRest { [pscustomobject]@{ Status = 404; Json = $null; Text = ''; Headers = @{} } }
        }
        $code = Invoke-AbstractSentinel -PassThru -Arguments @('workspace', 'install', '--items', 'workspace', '--non-interactive', '--no-update-check', '--settings', $set, '--report-dir', $dir, '--base', $script:Base)
        $code | Should -Be 5
        Remove-Item $dir -Recurse -Force
    }
}

Describe 'update' {
    It 'installs a version beside the running one and refuses a tampered file' {
        $root = Join-Path ([IO.Path]::GetTempPath()) ('abs-upd-' + [guid]::NewGuid().ToString('n'))
        $base = Join-Path $root 'base'
        New-Item -ItemType Directory -Path (Join-Path $base '_cli') -Force | Out-Null
        Copy-Item -Recurse (Join-Path $script:Base '_cli/abstract-sentinel') (Join-Path $base '_cli/abstract-sentinel')
        InModuleScope AbstractSentinel -Parameters @{ Root = $root; B = $base } {
            param($Root, $B)
            $script:S = New-AbsState
            $m = Get-Content (Join-Path $B '_cli/abstract-sentinel/manifest.json') -Raw | ConvertFrom-Json -Depth 100
            $dest = Install-AbsSentinelVersion -Base $B -Manifest $m -Root (Join-Path $Root 'mods')
            Test-Path (Join-Path $dest 'AbstractSentinel.psm1') | Should -BeTrue
            (Get-Content (Join-Path $dest 'install-source.txt') -Raw).Trim() | Should -Be $B
            Add-Content (Join-Path $B '_cli/abstract-sentinel/AbstractSentinel.psm1') '# tampered'
            $m2 = $m | ConvertTo-Json -Depth 100 | ConvertFrom-Json -Depth 100
            $m2.version = '9.9.9'
            { Install-AbsSentinelVersion -Base $B -Manifest $m2 -Root (Join-Path $Root 'mods') } | Should -Throw '*does not match the manifest*'
            Test-Path (Join-Path $Root 'mods/AbstractSentinel/9.9.9') | Should -BeFalse
            Test-AbsNewer '1.0.1' '1.0.0' | Should -BeTrue
            Test-AbsNewer '1.0.0' '1.0.0' | Should -BeFalse
        }
        Remove-Item $root -Recurse -Force
    }
}

Describe 'banner and header' {
    BeforeEach {
        InModuleScope AbstractSentinel {
            $script:S = New-AbsState
            $script:S.Settings = New-AbsSettings; $script:S.Settings.resourceGroup = 'rg1'; $script:S.Settings.workspace.name = 'ws1'
            $script:S.Account = [pscustomobject]@{ User = 'me@example.com'; SubscriptionId = 'sid'; SubscriptionName = 'Sub'; TenantId = 't' }
            $script:S.UpdateAvailable = '9.9.9'
        }
    }
    It 'without colour prints the same ASCII art and the plain lines, with no escape code' {
        InModuleScope AbstractSentinel {
            $script:S.Colour = $false
            foreach ($w in 120, 100, 80) {
                $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
                try { Show-AbsHeader -Width $w } finally { [Console]::SetOut($old) }
                $t = $sw.ToString()
                $t | Should -Not -Match ([char]27)
                $layout = Get-AbsBannerLayout -Width $w
                foreach ($row in $script:BannerArtPlain[$layout]) { $t.Contains($row) | Should -BeTrue }
                $t | Should -Match '#'
                $t | Should -Match 'me@example.com'; $t | Should -Match 'Sub \(sid\)'; $t | Should -Match 'ws1'; $t | Should -Match 'Update available\s+9\.9\.9'
            }
        }
    }
    It 'picks the layout by width, and the colour by what the terminal shows' {
        InModuleScope AbstractSentinel {
            Get-AbsBannerLayout -Width 120 | Should -Be 'A'
            Get-AbsBannerLayout -Width 110 | Should -Be 'A'
            Get-AbsBannerLayout -Width 100 | Should -Be 'B'
            Get-AbsBannerLayout -Width 90 | Should -Be 'B'
            Get-AbsBannerLayout -Width 89 | Should -Be 'C'
            $script:S.Colour = $true
            $ct = $env:COLORTERM; $term = $env:TERM
            $saved = @{}; foreach ($n in 'ABSTRACT_SENTINEL_TRUECOLOR', 'AZUREPS_HOST_ENVIRONMENT', 'POWERSHELL_DISTRIBUTION_CHANNEL', 'WT_SESSION', 'TERM_PROGRAM') { $saved[$n] = [Environment]::GetEnvironmentVariable($n); [Environment]::SetEnvironmentVariable($n, $null) }
            try {
                $env:TERM = 'xterm-256color'
                $env:COLORTERM = 'truecolor'; Get-AbsBannerColour | Should -Be 'true'
                $env:COLORTERM = '24bit'; Get-AbsBannerColour | Should -Be 'true'
                $env:COLORTERM = ''; Get-AbsBannerColour | Should -Be '256'
                $env:AZUREPS_HOST_ENVIRONMENT = 'cloud-shell/1.0'; Get-AbsBannerColour | Should -Be 'true'   # Cloud Shell sets no COLORTERM
                $env:ABSTRACT_SENTINEL_TRUECOLOR = '0'; Get-AbsBannerColour | Should -Be '256'
                $env:TERM = 'dumb'; Get-AbsBannerColour | Should -Be 'none'
                $env:TERM = 'xterm-256color'; $script:S.Colour = $false; Get-AbsBannerColour | Should -Be 'none'
            } finally { $env:COLORTERM = $ct; $env:TERM = $term; foreach ($n in $saved.Keys) { [Environment]::SetEnvironmentVariable($n, $saved[$n]) } }
        }
    }
    It 'colours the art in 24-bit, or in the 256-colour brand pink, with the header lines beside or below it' {
        InModuleScope AbstractSentinel {
            $script:S.Colour = $true
            $ct = $env:COLORTERM; $tc = $env:ABSTRACT_SENTINEL_TRUECOLOR
            try {
                foreach ($m in @(@('1', '38;2;'), @('0', '38;5;197'))) {
                    $env:ABSTRACT_SENTINEL_TRUECOLOR = $m[0]
                    foreach ($w in 120, 100, 80) {
                        $sw = [IO.StringWriter]::new(); $old = [Console]::Out; [Console]::SetOut($sw)
                        try { Show-AbsHeader -Width $w } finally { [Console]::SetOut($old) }
                        $t = $sw.ToString()
                        $t | Should -Match ([regex]::Escape($m[1]))
                        $t | Should -Match 'me@example.com'; $t | Should -Match 'update available 9\.9\.9'
                    }
                }
            } finally { $env:COLORTERM = $ct; $env:ABSTRACT_SENTINEL_TRUECOLOR = $tc }
            $script:BannerArt.Keys | Sort-Object | Should -Be @('A', 'B', 'C')
            $script:BannerArtWidth.A | Should -BeLessOrEqual 110
        }
    }
}
