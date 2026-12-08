#Requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '5.5.0' }
# Round 10: the Defender custom detections item (PREVIEW). Nothing here reaches Azure or Microsoft Graph.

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
            $script:S.Settings.resourceGroup = 'rg'; $script:S.Settings.workspace.name = 'ws'
            $script:S.NonInteractive = $true
            $script:S.Account = [pscustomobject]@{ User = 'lab@example.com'; SubscriptionId = '00000000-0000-0000-0000-000000000000'; SubscriptionName = 'Lab'; TenantId = 't' }
            # A stand-in for Defender: the detections it holds, by id, and the calls it got.
            $script:Held = @{}; $script:Calls = [System.Collections.Generic.List[string]]::new(); $script:Graph = 200
            Mock Connect-AbsAzure { }
            Mock Invoke-AbsRest {
                $script:Calls.Add("$Method $Resource $Path")
                if ($Resource -ne 'graph') { return [pscustomobject]@{ Status = 200; Json = $null; Text = '' } }
                if ($script:Graph -ne 200) { return [pscustomobject]@{ Status = $script:Graph; Json = $null; Text = '' } }
                $id = ($Path -split '/')[-1]
                if (-not $script:Held.ContainsKey($id)) { return [pscustomobject]@{ Status = 404; Json = $null; Text = '' } }
                if ($Method -eq 'DELETE') { $script:Held.Remove($id); return [pscustomobject]@{ Status = 204; Json = $null; Text = '' } }
                if ($Method -eq 'PATCH') { $script:Held[$id] = $Body.status }
                return [pscustomobject]@{ Status = 200; Json = [pscustomobject]@{ id = $id; status = $script:Held[$id] }; Text = '' }
            }
        }
    }
}

Describe 'the item is installed by its own id and nothing else' {
    BeforeEach { New-TestState }
    It 'no group name brings it' {
        InModuleScope AbstractSentinel {
            (Resolve-AbsItemList 'defender-detections').id | Should -Be 'defender-detections'
            $groups = @($script:S.Manifest.items | ForEach-Object { $_.aliases } | Where-Object { $_ } | Select-Object -Unique)
            $groups.Count | Should -BeGreaterThan 5
            foreach ($g in $groups) { @(Resolve-AbsItemList $g | ForEach-Object id) | Should -Not -Contain 'defender-detections' }
        }
    }
    It 'the defaults of content install and update, and every full choice, leave it out' {
        InModuleScope AbstractSentinel {
            @(Get-AbsSectionItems 'content' @{} 'content' | ForEach-Object id) | Should -Be @('content')
            foreach ($c in 'dataplane', 'content', 'dataplane-content', 'everything') {
                @((ConvertTo-AbsSolutionParameters -Settings $script:S.Settings -Choice $c).Keys) -match 'etection' | Should -BeNullOrEmpty
            }
        }
    }
    It 'is never a deployment stack' {
        InModuleScope AbstractSentinel { Get-AbsStackPlan (Get-AbsItem -Id 'defender-detections') | Should -BeNullOrEmpty }
    }
}

Describe 'status reads Defender' {
    BeforeEach { New-TestState }
    BeforeAll {
        $script:Dep = { [pscustomobject]@{ properties = [pscustomobject]@{ provisioningState = 'Succeeded'; timestamp = '2026-12-07T00:00:00Z'; templateHash = 'h' } } }
    }
    It 'counts on, off and missing' {
        InModuleScope AbstractSentinel -Parameters @{ Dep = $script:Dep } {
            param($Dep)
            Mock Get-AbsArm $Dep; Mock Get-AbsTemplateHash { 'h' }
            $i = Get-AbsItem -Id 'defender-detections'
            foreach ($d in $i.detections) { $script:Held[$d.id] = 'disabled' }
            $script:Held[$i.detections[0].id] = 'enabled'
            $st = Get-AbsTemplateStatus $i
            $st.State | Should -Be 'installed'; $st.Detail | Should -Match '1 on, 3 off, 0 missing'
            $script:Held.Remove($i.detections[1].id)
            (Get-AbsTemplateStatus $i).State | Should -Be 'partly installed'
        }
    }
    It 'says so when Defender cannot be read, and asks once' {
        InModuleScope AbstractSentinel -Parameters @{ Dep = $script:Dep } {
            param($Dep)
            Mock Get-AbsArm $Dep; Mock Get-AbsTemplateHash { 'h' }
            $script:Graph = 403
            (Get-AbsTemplateStatus (Get-AbsItem -Id 'defender-detections')).Detail | Should -Match 'was not read \(needs CustomDetection.ReadWrite.All'
            @($script:Calls | Where-Object { $_ -match 'detectionRules' }).Count | Should -Be 1
        }
    }
    It 'leaves the other items alone' {
        InModuleScope AbstractSentinel -Parameters @{ Dep = $script:Dep } {
            param($Dep)
            Mock Get-AbsArm $Dep; Mock Get-AbsTemplateHash { 'h' }
            (Get-AbsTemplateStatus (Get-AbsItem -Id 'rule-finding')).Detail | Should -Not -Match 'Defender'
            @($script:Calls | Where-Object { $_ -match 'graph' }).Count | Should -Be 0
        }
    }
}

Describe 'every other item installs as before' {
    BeforeEach { New-TestState }
    It 'an ordinary item deploys and reads nothing from Defender (the round 10 lab run stopped here)' {
        InModuleScope AbstractSentinel {
            Mock Initialize-AbsResourceGroup { $true }; Mock Test-AbsPrerequisites { $true }; Mock Get-AbsWorkspaceRegion { 'eastus' }
            Mock Invoke-AbsTemplatePreview { @() }; Mock Confirm-AbsChange { $true }
            Mock Invoke-AbsTemplateDeploy { [pscustomobject]@{ State = 'Succeeded'; Outputs = @{}; Error = '' } }
            Install-AbsTemplateItem -Item (Get-AbsItem -Id 'rule-finding') | Should -BeTrue
            @($script:Calls | Where-Object { $_ -match 'graph' }).Count | Should -Be 0
        }
    }
}

Describe 'install and update' {
    BeforeEach {
        New-TestState
        InModuleScope AbstractSentinel {
            Mock Initialize-AbsResourceGroup { $true }; Mock Test-AbsPrerequisites { $true }; Mock Get-AbsWorkspaceRegion { 'eastus' }
            Mock Invoke-AbsTemplatePreview { @() }; Mock Confirm-AbsChange { $true }
            Mock Get-AbsTemplateStatus { [pscustomobject]@{ State = 'installed'; Detail = 'x'; Deployment = $null } }
            # The template writes every detection off.
            Mock Invoke-AbsTemplateDeploy { foreach ($d in (Get-AbsItem -Id 'defender-detections').detections) { $script:Held[$d.id] = 'disabled' }; [pscustomobject]@{ State = $script:DeployState; Outputs = @{}; Error = 'boom' } }
            Mock Get-AbsDeployFailureHint { '' }
            $script:DeployState = 'Succeeded'
        }
    }
    It 'a new install leaves all four off' {
        InModuleScope AbstractSentinel {
            Install-AbsTemplateItem -Item (Get-AbsItem -Id 'defender-detections') | Should -BeTrue
            @($script:Held.Values | Select-Object -Unique) | Should -Be @('disabled'); $script:Held.Count | Should -Be 4
            @($script:Calls | Where-Object { $_ -like 'PATCH*' }).Count | Should -Be 0
            Should -Invoke Invoke-AbsTemplateDeploy -Times 1 -Exactly -ParameterFilter { -not $Stack }
        }
    }
    It 'an update keeps on the one the customer turned on, also when the deployment fails' {
        InModuleScope AbstractSentinel {
            foreach ($state in 'Succeeded', 'Failed') {
                $i = Get-AbsItem -Id 'defender-detections'
                foreach ($d in $i.detections) { $script:Held[$d.id] = 'disabled' }
                $script:Held[$i.detections[2].id] = 'enabled'; $script:DeployState = $state
                Install-AbsTemplateItem -Item $i -Action 'update' | Should -Be ($state -eq 'Succeeded')
                $script:Held[$i.detections[2].id] | Should -Be 'enabled'
                @($script:Held.Values | Where-Object { $_ -eq 'enabled' }).Count | Should -Be 1
            }
        }
    }
    It 'a preview changes nothing' {
        InModuleScope AbstractSentinel {
            $script:S.WhatIf = $true
            Install-AbsTemplateItem -Item (Get-AbsItem -Id 'defender-detections') | Should -BeTrue
            Should -Invoke Invoke-AbsTemplateDeploy -Times 0 -Exactly
            @($script:Calls | Where-Object { $_ -match '^(PATCH|DELETE|PUT|POST)' }).Count | Should -Be 0
        }
    }
}

Describe 'remove' {
    BeforeEach { New-TestState; InModuleScope AbstractSentinel { Mock Confirm-AbsChange { $true } } }
    It 'deletes the four by id and reads each back as gone, also without a deployment record' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsArm { $null }
            $i = Get-AbsItem -Id 'defender-detections'
            foreach ($d in $i.detections) { $script:Held[$d.id] = 'disabled' }
            $script:Held['someone-elses'] = 'enabled'
            Remove-AbsTemplateItem $i | Should -BeTrue
            @($script:Held.Keys) | Should -Be @('someone-elses')
            @($script:Calls | Where-Object { $_ -like 'DELETE graph*' }).Count | Should -Be 4
            $script:S.Removed.Count | Should -Be 4
        }
    }
    It 'deletes the deployment record too, once the detections are gone' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsArm { [pscustomobject]@{ id = 'x' } }
            Remove-AbsTemplateItem (Get-AbsItem -Id 'defender-detections') | Should -BeTrue
            @($script:Calls | Where-Object { $_ -like 'DELETE *deployments/abstract-piece-defender-detections*' }).Count | Should -Be 1
        }
    }
    It 'without the permission it removes nothing, keeps the record, fails and says what to do' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsArm { [pscustomobject]@{ id = 'x' } }
            $script:Graph = 403
            Remove-AbsTemplateItem (Get-AbsItem -Id 'defender-detections') | Should -BeFalse
            @($script:Calls | Where-Object { $_ -like 'DELETE*' }).Count | Should -Be 0
            $script:S.ExitCode | Should -Be 1
        }
    }
    It 'a no leaves everything' {
        InModuleScope AbstractSentinel {
            Mock Get-AbsArm { $null }; Mock Confirm-AbsChange { $false }
            $i = Get-AbsItem -Id 'defender-detections'; $script:Held[$i.detections[0].id] = 'enabled'
            Remove-AbsTemplateItem $i | Should -BeFalse
            $script:Held.Count | Should -Be 1
        }
    }
}
