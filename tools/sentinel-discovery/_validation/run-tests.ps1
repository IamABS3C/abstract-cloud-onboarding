#Requires -Version 7.0
# Offline test of Get-SentinelInventory.ps1 against the stub az in ./bin. Never contacts Azure:
# the stub is first on PATH and AZURE_CONFIG_DIR points at an empty folder, so a real az would be signed out.
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$kit = Split-Path $here -Parent
$script = Join-Path $kit 'Get-SentinelInventory.ps1'
$work = Join-Path $here 'run'
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Path $work | Out-Null
& chmod +x (Join-Path $here 'bin/az')
$env:PATH = (Join-Path $here 'bin') + [IO.Path]::PathSeparator + $env:PATH
$env:AZURE_CONFIG_DIR = (New-Item -ItemType Directory -Path (Join-Path $work 'empty-azure-config')).FullName
$script:failed = 0
$script:passed = 0
$lines = [System.Collections.Generic.List[string]]::new()
function Check([bool]$Cond, [string]$Msg) {
    if ($Cond) { $script:passed++; $lines.Add("PASS  $Msg") } else { $script:failed++; $lines.Add("FAIL  $Msg") }
}
function Csv($dir, $name) { Import-Csv -Path (Join-Path $dir $name) }
function Header($dir, $name) { (Get-Content -Path (Join-Path $dir $name) -TotalCount 1) }

$expectedFiles = 'workspace.csv', 'subscriptions_in_scope.csv', 'workspaces_visible.csv', 'linked_services.csv', 'tables.csv', 'usage_daily.csv',
    'data_connectors.csv', 'data_connector_definitions.csv', 'data_connector_templates.csv', 'connector_health.csv', 'content_hub_solutions.csv',
    'dcr_dataflows.csv', 'dcr_datasources.csv', 'dces.csv', 'dcr_associations.csv', 'agents.csv', 'cef_senders.csv', 'syslog_senders.csv',
    'analytic_rules.csv', 'rule_table_map.csv', 'analytic_rule_health.csv', 'read_errors.csv', 'summary.json',
    'workspace_functions.csv', 'content_table_map.csv', 'sentinel_settings.csv', 'data_exports.csv', 'watchlists.csv', 'automation_rules.csv', 'table_profile.csv', 'benefits_used.csv', 'soc_recommendations.csv', 'summary_rules.csv', 'workbooks.csv', 'playbooks.csv', 'licenses.csv', 'tenant_settings.csv', 'caller_permissions.csv', 'locks.csv', 'defender_plans.csv', 'private_link_scopes.csv', 'policy_assignments.csv', 'key_vaults.csv',
    'sentinel_audit.csv', 'dcr_log_errors.csv', 'dcr_error_logging.csv', 'dedicated_clusters.csv', 'workspace_transforms.csv', 'split_tables.csv',
    'sentinel_scope_tables.csv', 'lighthouse.csv', 'workspace_manager.csv', 'logic_apps_standard.csv'
$files13 = $expectedFiles | Where-Object { $_ -in @('sentinel_audit.csv', 'dcr_log_errors.csv', 'dcr_error_logging.csv', 'dedicated_clusters.csv', 'workspace_transforms.csv', 'split_tables.csv', 'sentinel_scope_tables.csv', 'lighthouse.csv', 'workspace_manager.csv', 'logic_apps_standard.csv') }

foreach ($scenario in 'happy', 'happy-urlparams', 'denied') {
    $lines.Add("== scenario: $scenario")
    $out = Join-Path $work $scenario
    $log = Join-Path $work "$scenario-calls.jsonl"
    $env:SENTINV_SCENARIO = $(if ($scenario -eq 'denied') { 'denied' } else { 'happy' })
    $env:SENTINV_CALLLOG = $log
    $env:SENTINV_FORCE_URLPARAMS = $(if ($scenario -eq 'happy-urlparams') { '1' } else { '0' })
    $console = & pwsh -NoProfile -File $script -SubscriptionId 00000000-0000-0000-0000-000000000000 -ResourceGroup rg-sentinel -WorkspaceName law-sentinel -OutDir $out 2>&1
    $code = $LASTEXITCODE
    $console | Set-Content -Path (Join-Path $work "$scenario-console.txt")
    Check ($code -eq 0) "script exits 0 (got $code)"
    Check (Test-Path "$out.zip") 'zip written'
    foreach ($f in $expectedFiles) { Check (Test-Path (Join-Path $out $f)) "file present: $f" }

    # Safety: every az call is account show, version, or rest GET/POST to the allowlisted hosts.
    $calls = Get-Content $log | ForEach-Object { $_ | ConvertFrom-Json }
    $argvs = $calls | Where-Object { $_.PSObject.Properties['argv'] } | ForEach-Object { ($_.argv -join ' ') }
    $bad = $argvs | Where-Object { $_ -notmatch '^(account show|version|rest) ' -and $_ -ne 'version --output json' }
    Check (-not $bad) 'only az account show / version / rest were invoked'
    $rest = $calls | Where-Object { $_.PSObject.Properties['method'] }
    Check (-not ($rest | Where-Object { $_.method -notin @('get', 'post') })) 'rest methods are only get/post'
    Check (-not ($rest | Where-Object { $_.method -eq 'get' -and $_.url -notmatch '^https://management\.azure\.com/' -and $_.url -notmatch '^https://graph\.microsoft\.com/v1\.0/(subscribedSkus|policies/authorizationPolicy)\?(\$|%24)select=' })) 'every GET goes to management.azure.com, or is one of the two allowed Graph reads'
    Check (-not ($rest | Where-Object { $_.url -match 'graph\.microsoft\.com' -and $_.method -ne 'get' })) 'Graph is only ever read'
    Check (-not ($rest | Where-Object { $_.method -eq 'post' -and $_.url -notmatch '^https://management\.azure\.com/providers/Microsoft\.ResourceGraph/resources\?api-version=2024-04-01$' -and $_.url -notmatch '^https://api\.loganalytics\.io/v1/workspaces/[0-9a-f-]{36}/query$' })) 'every POST is a Resource Graph or Log Analytics query'
    Check (-not ($calls | Where-Object { $_.PSObject.Properties['UNEXPECTED'] -or $_.PSObject.Properties['UNEXPECTED_METHOD'] -or $_.PSObject.Properties['UNEXPECTED_POST'] })) 'stub saw no unexpected command'
    if ($scenario -eq 'happy-urlparams') {
        Check ([bool]($rest | Where-Object { $_.usedUrlParams -and $_.url -match 'skipToken' })) 'Windows path: nextLink query string passed via --url-parameters and decoded'
    }

    $sum = Get-Content (Join-Path $out 'summary.json') -Raw | ConvertFrom-Json -Depth 50
    Check ($sum.readOnly -eq $true) 'summary.json readOnly=true'
    Check ($null -ne $sum.areas.tables) 'summary.json has nested area objects (no depth truncation)'

    # Header-only CSV still has its header
    Check ((Header $out 'linked_services.csv') -eq '"Name","Id","ResourceId","WriteAccessResourceId","ProvisioningState"') 'linked_services.csv header is fixed'

    $tables = Csv $out 'tables.csv'
    Check ([bool]($tables | Where-Object TableName -eq 'CommonSecurityLog')) 'tables: page 2 of Tables API read (nextLink followed, skip token decoded)'
    Check (($tables | Where-Object TableName -eq 'meraki_CL').IngestionPath -like 'Classic*') 'tables: Classic subtype labelled'
    Check (($tables | Where-Object TableName -eq 'SecurityEvent').Source -eq 'Usage only') 'tables: Usage-only table kept'
    Check (($tables | Where-Object TableName -eq 'Heartbeat').FreeGB -eq '1.5') 'tables: free volume kept'
    Check (($tables | Where-Object TableName -eq 'CommonSecurityLog').BillableGBPerDay -eq '230.4167') 'tables: GB/day = billable / 30'

    $rules = Csv $out 'analytic_rules.csv'
    Check ([bool]($rules | Where-Object { $_.Kind -eq 'NRT' -and $_.ApiVersions -eq '2025-07-01-preview' })) 'rules: preview-only NRT rule captured and labelled preview'
    $nrt = $rules | Where-Object Kind -eq 'NRT'
    Check ($nrt.TablesReferenced -eq 'CommonSecurityLog') 'rules: NRT maps to CommonSecurityLog only (comment mention of Syslog ignored)'
    $asim = $rules | Where-Object DisplayName -eq 'ASIM DNS rare domain'
    Check ($asim.FunctionsReferenced -eq '_Im_Dns' -and $asim.TablesReferenced -eq 'Heartbeat') 'rules: ASIM function and table both recorded'
    Check ([bool]($rules | Where-Object { $_.Kind -eq 'Fusion' -and $_.ApiVersions -eq '2025-09-01;2025-07-01-preview' })) 'rules: GA+preview union keeps one row per id'
    $o365 = $rules | Where-Object DisplayName -eq 'Office file download burst'
    Check ($o365.TablesReferenced -eq 'OfficeActivity' -and $o365.TableNamesInTextOnly -eq 'Operation') 'rules: column named like a table (Operation) is tagged text-only, not a table; string literal "Event" ignored'
    $map = Csv $out 'rule_table_map.csv'
    Check ([bool]($map | Where-Object { $_.RuleName -eq 'Office file download burst' -and $_.Reference -eq 'OfficeActivity' -and $_.MatchType -eq 'table-position' })) 'rule map: OfficeActivity = table-position'
    Check ([bool]($map | Where-Object { $_.RuleName -eq 'Office file download burst' -and $_.Reference -eq 'Operation' -and $_.MatchType -eq 'text-only' })) 'rule map: Operation = text-only'
    Check (-not ($map | Where-Object { $_.RuleName -eq 'Office file download burst' -and $_.Reference -eq 'Event' })) 'rule map: table name inside a string literal not matched'
    Check ([bool]($map | Where-Object { $_.RuleName -eq 'ASIM DNS rare domain' -and $_.Reference -eq 'Heartbeat' -and $_.MatchType -eq 'table-position' })) 'rule map: table inside join ( ... ) = table-position'

    # 1.1.0 areas
    $fn = Csv $out 'workspace_functions.csv'
    $vim = $fn | Where-Object FunctionAlias -eq 'vimDnsInfobloxNIOS'
    Check ($vim.Kind -eq 'Function' -and $vim.AsimSchema -eq 'Dns' -and $vim.AsimRole -eq 'source-specific' -and $vim.AsimSource -eq 'InfobloxNIOS') 'functions: ASIM source-specific parser classified (schema, role, source)'
    Check (($fn | Where-Object FunctionAlias -eq 'imDns').AsimRole -eq 'unifying') 'functions: workspace unifying parser classified'
    Check (($fn | Where-Object FunctionAlias -eq 'FortinetFW').AsimSchema -eq '') 'functions: custom non-ASIM parser has no ASIM schema'
    Check (($fn | Where-Object DisplayName -eq 'Fortinet traffic to high value assets').Kind -eq 'HuntingQuery') 'functions: hunting query recognised by category'
    $cm = Csv $out 'content_table_map.csv'
    $has = { param($ct, $cn, $rt, $ref) [bool]($cm | Where-Object { $_.ContentType -eq $ct -and $_.ContentName -eq $cn -and $_.ReferenceType -eq $rt -and $_.Reference -eq $ref }) }
    Check (& $has 'AnalyticsRule' 'NXDOMAIN burst (workspace ASIM)' 'function' 'imDns') 'content map: rule -> workspace unifying parser'
    Check (& $has 'Function' 'imDns' 'function' 'vimDnsInfobloxNIOS') 'content map: unifying parser -> source parser'
    Check (& $has 'Function' 'imDns' 'function' '_Im_Dns') 'content map: unifying parser -> built-in parser'
    Check (& $has 'Function' 'vimDnsInfobloxNIOS' 'table' 'Syslog') 'content map: source parser -> Syslog inside a let ... { } body (so the chain reaches the table)'
    Check (-not (& $has 'Function' 'imDns' 'function' 'imDns')) 'content map: a parser that wraps itself in let imDns = ... is not its own dependency'
    Check (& $has 'HuntingQuery' 'Fortinet traffic to high value assets' 'function' 'FortinetFW') 'content map: hunting query -> custom parser'
    Check (& $has 'HuntingQuery' 'Fortinet traffic to high value assets' 'watchlist' 'highValueAsset') 'content map: watchlist alias captured from inside a string literal'
    Check (& $has 'AnalyticsRule' 'Office file download burst' 'table' 'OfficeActivity') 'content map: v1 rule references still present'
    Check ([bool]($cm | Where-Object { $_.ContentName -eq 'FortinetFW' -and $_.Reference -eq 'CommonSecurityLog' -and $_.MatchType -eq 'table-position' })) 'content map: table later in a multi-line "let x = union a, T |" list is table-position'
    Check (& $has 'HuntingQuery' 'Fortinet traffic to high value assets' 'table' 'Syslog') 'content map: a URL inside a string is not taken for a comment'
    $set = Csv $out 'sentinel_settings.csv'
    if ($scenario -eq 'denied') {
        Check ((Csv $out 'read_errors.csv' | Where-Object { $_.Area -like 'sentinel_settings*' -and $_.SuggestedRole -like '*Sentinel Reader*' }).Count -ge 1) 'denied: settings 403 recorded with the Sentinel Reader role'
    } else {
        Check ((($set | Where-Object Kind -eq 'Ueba').DataSources) -match 'SigninLogs') 'settings: UEBA data sources listed'
    }
    Check ((Csv $out 'data_exports.csv' | Where-Object { $_.TableNames -eq 'Heartbeat' -and $_.DestinationType -eq 'EventHub' }).Count -eq 1) 'data exports: table and Event Hub destination listed'
    Check (-not (Select-String -Path (Join-Path $out 'watchlists.csv'), (Join-Path $out 'automation_rules.csv') -Pattern '@contoso\.com' -Quiet)) 'privacy: no creator e-mail written for watchlists or automation rules'
    Check ((Csv $out 'automation_rules.csv').Count -eq 1) 'automation rules listed'
    Check ((Csv $out 'benefits_used.csv' | Where-Object BenefitType -eq 'Microsoft365E5').BenefitGB -eq '41.5') 'benefits: E5 grant used read from Operation'
    Check ((Csv $out 'soc_recommendations.csv' | Where-Object { $_.RecommendationTypeId -eq 'Precision_DataValue' }).TableName -eq 'Event') 'SOC optimization: data-value table name surfaced'
    Check (-not ($rest | Where-Object { $_.method -ne 'get' -and $_.url -match 'recommendations' })) 'SOC optimization: only GET (never PATCH or triggerEvaluation)'
    Check ((Csv $out 'summary_rules.csv').Count -eq 3) 'summary rules listed'
    Check (& $has 'SummaryRule' 'sr-event' 'table' 'Event') 'summary rules: the table a summary rule reads is in the content map'
    $wbs = Csv $out 'workbooks.csv'
    Check ($wbs.Count -eq 1 -and $wbs.DisplayName -eq 'Workbook wb-mine' -and $wbs.QueryCount -eq '3') 'workbooks: only this workspace''s, nested queries found'
    Check ((@($cm | Where-Object { $_.ContentType -eq 'Workbook' -and $_.Reference -eq 'Syslog' })).Count -eq 1) 'workbooks: Syslog named in two queries gives one row'
    Check (& $has 'Workbook' 'Workbook wb-mine' 'table' 'CommonSecurityLog') 'workbooks: tables they read are in the content map'
    Check (-not (Select-String -Path (Join-Path $out 'workbooks.csv') -Pattern 'summarize count' -Quiet)) 'workbooks: query text not written'
    if ($scenario -ne 'denied') { Check ((Csv $out 'workspace.csv').SentinelDataLakeResourceIds -like '*sentinelplatformservices/lake1') 'data lake: onboarding resource reported in workspace.csv' }
    Check ((Csv $out 'playbooks.csv').Name -eq 'pb-enrich') 'playbooks: Sentinel-triggered Logic App listed'
    # 1.2.1 areas
    if ($scenario -eq 'denied') {
        Check ((Csv $out 'read_errors.csv' | Where-Object { $_.Area -eq 'licenses' -and $_.SuggestedRole -like '*Global Reader*' }).Count -ge 1) 'denied: Graph 403 recorded with the Entra role to grant'
    } else {
        $lic = Csv $out 'licenses.csv'
        Check ((($lic | Where-Object SentinelGrantEligible -eq 'true').SkuPartNumber -join ',') -eq 'Microsoft_365_E7,SPE_E5') 'licenses: E5 and E7 marked eligible for the Sentinel data grant, others not'
        Check ((Csv $out 'tenant_settings.csv').Value -eq 'false') 'tenant settings: users cannot register apps'
        $dp = @(Csv $out 'defender_plans.csv')
        Check ($dp.Count -ge 1 -and -not ($dp | Where-Object { $_.Plan -ne 'VirtualMachines' -or $_.SubPlan -ne 'P2' })) 'Defender plans: Servers P2 found in each searched subscription, Free plans left out'
    }
    $perm = Csv $out 'caller_permissions.csv'
    Check (($perm | Where-Object Check -eq 'CanDeployTemplates').Value -eq 'true' -and ($perm | Where-Object Check -eq 'CanAssignRoles').Value -eq 'false') 'caller permissions: wildcard actions and notActions both honoured'
    Check ((Csv $out 'locks.csv').Level -eq 'CanNotDelete') 'locks listed once each'
    $pls = Csv $out 'private_link_scopes.csv'
    Check ($pls.IngestionAccessMode -eq 'PrivateOnly' -and $pls.IncludesThisWorkspace -eq 'true') 'network: private-only ingestion scope that holds this workspace detected'
    $pa = Csv $out 'policy_assignments.csv'
    $deny = @($pa | Where-Object Effect -eq 'Deny'); $mod = @($pa | Where-Object Effect -eq 'Modify')
    Check ($pa.Count -eq 2 -and $deny.Count -eq 1 -and $deny[0].MayBlockDeploy -eq 'true') 'policy: only assignments that reach the workspace RG; parameterised Deny effect resolved'
    Check ($mod.Count -eq 1 -and $mod[0].Scope -like '/providers/Microsoft.Management/managementGroups/*' -and $mod[0].MayBlockDeploy -eq 'true') 'policy: management-group assignment read (scope above the subscription); Modify that turns off public access flagged'
    Check ((Csv $out 'key_vaults.csv').Name -eq 'kv-sec') 'key vaults listed'
    $prof = Csv $out 'table_profile.csv'
    Check ([bool]($prof | Where-Object { $_.TableName -eq 'AzureDiagnostics' -and $_.Value2 -eq 'AzureFirewallNetworkRule' })) 'profile: Analytics table broken down'
    Check (-not ($prof | Where-Object { $_.TableName -in @('Event', 'SecurityEvent') })) 'profile: Basic-plan and unknown-plan tables never profiled'
    Check ([bool]($prof | Where-Object { $_.TableName -eq 'meraki_CL' -and $_.Dimension1 -eq '_ResourceId' })) 'profile: a table with no named columns is broken down by _ResourceId'
    Check (-not ($rest | Where-Object { $_.query -match '^let base = (CommonSecurityLog|Syslog)\b' })) 'profile: CommonSecurityLog and Syslog left to the sender breakdowns'
    Check (-not ($rest | Where-Object { $_.query -match '^let base = (Event|SecurityEvent)\b' })) 'profile: no query was sent for a Basic or unknown-plan table'

    $dc = Csv $out 'data_connectors.csv'
    Check ([bool]($dc | Where-Object Kind -eq 'GenericUI')) 'connectors: preview-only GenericUI kind captured'
    # Learn's preview sample gives APIPolling the same resource name as GenericUI, so only one of the two can survive the union.
    Check ([bool]($dc | Where-Object { $_.Kind -eq 'ThreatIntelligenceTaxii' -and $_.ApiVersions -eq '2025-07-01-preview' })) 'connectors: preview-only ThreatIntelligenceTaxii kind captured and labelled preview'
    Check ([bool]($dc | Where-Object { $_.Kind -eq 'MicrosoftCloudAppSecurity' -and $_.ApiVersions -eq '2025-09-01;2025-07-01-preview' })) 'connectors: GA page 2 (nextLink with encoded + and =) read and unioned with preview'
    $raw = Get-Content (Join-Path $out 'data_connectors.csv') -Raw
    Check ($raw -notmatch '"password"|clientSecret|"apiKey"') 'connectors: no auth/secret fields exported'

    $hub = Csv $out 'content_hub_solutions.csv'
    Check (($hub | Select-Object -First 1).UpdateAvailable -eq 'true') 'content hub: installed 2.0.0 < catalog 2.1.0 -> UpdateAvailable=true'
    Check ([bool]((Csv $out 'data_connector_templates.csv') | Where-Object DisplayName -like 'Common Event Format*')) 'connector templates: DataConnector-kind template listed'

    $flows = Csv $out 'dcr_dataflows.csv'
    Check ([bool]($flows | Where-Object { $_.DcrName -eq 'dcr-cef' -and $_.SendsToThisWorkspace -eq 'true' -and $_.OutputTable -eq 'CommonSecurityLog' -and $_.TransformKql -like 'source*' })) 'DCR: CEF flow, transform and target workspace resolved'
    Check ([bool]($flows | Where-Object { $_.DcrName -eq 'myCollectionRule' -and $_.InputStream -eq 'Microsoft-Syslog' -and $_.OutputTable -eq 'Syslog' -and $_.DataSourceTypes -eq 'syslog' })) 'DCR: Learn sample flow mapped (page 1 of Resource Graph)'
    Check ([bool]($flows | Where-Object DcrName -eq 'dcr-cef')) 'DCR: Resource Graph $skipToken page 2 read'
    Check ([bool]($flows | Where-Object { $_.DcrKind -eq 'WorkspaceTransforms' -and $_.InputStream -eq 'Microsoft-Table-LAQueryLogs' -and $_.OutputTable -eq 'LAQueryLogs' -and $_.SendsToThisWorkspace -eq 'true' })) 'DCR: workspace transformation stream Microsoft-Table-X maps to table X'
    $src = Csv $out 'dcr_datasources.csv'
    Check ([bool]($src | Where-Object { $_.SourceType -eq 'windowsEventLogs' -and $_.XPathQueries -like 'Security!*' })) 'DCR: data sources flattened (xPath)'
    $assoc = Csv $out 'dcr_associations.csv'
    Check ([bool]($assoc | Where-Object { $_.TargetResourceType -eq 'Microsoft.HybridCompute/machines' -and $_.DcrName -eq 'dcr-cef' -and $_.DcrVisible -eq 'true' })) 'DCRA: Arc machine association joined to its DCR'
    Check ([bool]($assoc | Where-Object TargetResourceType -eq 'Microsoft.Compute/virtualMachines')) 'DCRA: VM association listed'

    $ws = Csv $out 'workspace.csv'
    Check ($ws.SentinelSolutionSku -eq 'Unified' -and $ws.LogAnalyticsSku) 'workspace: LA sku and Sentinel solution sku both captured'
    $cef = Csv $out 'cef_senders.csv'
    Check (($cef | Where-Object DeviceVendor -eq 'Fortinet').BilledGB -eq '180.123456789') 'CEF: numbers written with invariant culture'
    Check ((Csv $out 'syslog_senders.csv').ProcessNames -eq 'urls;flows') 'Syslog: dynamic arrays flattened with ;'
    Check (((Csv $out 'agents.csv') | Where-Object AgentType -eq 'AMA').Computer -eq 'cef-collector-01') 'agents: AMA identified'

    # 1.3.0 areas: every file has a State column and is never empty, so a zero always says why
    foreach ($f in $files13) {
        Check ((Header $out $f) -like '"State",*') "1.3: $f starts with a State column"
        Check (@(Csv $out $f).Count -ge 1) "1.3: $f is never empty (a read that finds nothing writes a State row)"
    }
    $del = @(Csv $out 'dcr_error_logging.csv'); $cl = @(Csv $out 'dedicated_clusters.csv'); $lh = @(Csv $out 'lighthouse.csv'); $wm = @(Csv $out 'workspace_manager.csv')
    if ($scenario -eq 'denied') {
        Check ((Csv $out 'sentinel_audit.csv').State -eq 'not enabled') 'audit: no diagnostic setting and no SentinelAudit table = not enabled'
        Check ((Csv $out 'dcr_log_errors.csv').State -eq 'not readable') 'DCR errors: a refused query = not readable, never none'
        $cef = $del | Where-Object DcrName -eq 'dcr-cef'
        Check ($cef.State -eq 'not readable' -and $cef.ErrorsLast7Days -eq '') 'DCR error logging: refused rule = not readable, and its error count is unknown, not 0'
        Check (($del | Where-Object DcrName -eq 'ws-transforms').State -eq 'not enabled') 'DCR error logging: no diagnostic setting = not enabled'
        Check ($cl.Count -eq 1 -and $cl[0].State -eq 'not readable' -and $cl[0].LinkedToThisWorkspace -eq 'true' -and $cl[0].AssociatedWorkspaceCount -eq '') 'cluster: the linked cluster refused = not readable, still named, workspace count blank'
        Check ($lh.Count -ge 1 -and -not ($lh | Where-Object State -ne 'not readable')) 'Lighthouse: refused on every subscription = not readable, never none'
        Check ($wm.Count -eq 1 -and $wm[0].State -eq 'not readable') 'workspace manager: 403 = not readable'
        Check ([bool](Csv $out 'read_errors.csv' | Where-Object { $_.Area -eq 'lighthouse' -and $_.FailureClass -eq '403' })) 'denied: Lighthouse 403 recorded in read_errors.csv'
    } else {
        $au = @(Csv $out 'sentinel_audit.csv')
        Check ($au.Count -eq 2 -and -not ($au | Where-Object State -ne 'found') -and $au[0].AuditSetting -like 'on, to this workspace*') 'audit: audited changes listed, auditing setting read as on'
        $le = @(Csv $out 'dcr_log_errors.csv')
        Check ($le.Count -eq 1 -and $le[0].State -eq 'found' -and $le[0].DcrName -eq 'dcr-cef' -and $le[0].DcrVisible -eq 'true' -and $le[0].Errors -eq '12') 'DCR errors: rows joined to a listed rule'
        $cef = $del | Where-Object DcrName -eq 'dcr-cef'
        Check ($cef.State -eq 'to this workspace' -and $cef.ErrorsLast7Days -eq '12' -and $cef.DiagnosticSettings -eq 'dcr-errors') 'DCR error logging: LogErrors to this workspace, error count joined'
        $wtr = $del | Where-Object DcrName -eq 'ws-transforms'
        Check ($wtr.State -eq 'not enabled' -and $wtr.ErrorsLast7Days -eq '') 'DCR error logging: no setting = not enabled, error count blank (unknown), never 0'
        $mcr = $del | Where-Object DcrName -eq 'myCollectionRule'
        Check ($mcr.State -eq 'elsewhere' -and $mcr.ErrorsLast7Days -eq '') 'DCR error logging: allLogs to another workspace = elsewhere, error count blank (unknown), never 0'
        Check ((($del | Where-Object DcrName -eq 'herCollectionRule').ErrorLogsElsewhere) -like 'storageAccountId *') 'DCR error logging: a storage-only setting = elsewhere'
        Check ((($del | Select-Object -First 2).DcrName -join ',') -eq 'dcr-cef,ws-transforms') 'DCR error logging: the rules that send to this workspace come first'
        $lk = @($cl | Where-Object LinkedToThisWorkspace -eq 'true')
        Check ($lk.Count -eq 1 -and $lk[0].Source -eq 'workspace link; Resource Graph' -and $lk[0].CommitmentGBPerDay -eq '1000' -and $lk[0].BillingType -eq 'Cluster' -and $lk[0].CustomerManagedKey -eq 'true' -and $lk[0].AvailabilityZones -eq 'true' -and $lk[0].AssociatedWorkspaceCount -eq '2') 'cluster: linked cluster read by GET (tier, billing, key, zones, workspaces)'
        Check ([bool]($cl | Where-Object { $_.ClusterName -eq 'cl-other' -and $_.LinkedToThisWorkspace -eq 'false' -and $_.CustomerManagedKey -eq 'false' })) 'cluster: another visible cluster listed, not linked'
        $wt = @(Csv $out 'workspace_transforms.csv')
        Check ((($wt | ForEach-Object { $_.TableName }) -join ',') -eq 'LAQueryLogs,Event' -and -not ($wt | Where-Object DcrName -ne 'ws-transforms') -and $wt[0].IsWorkspaceDefaultDcr -eq 'true' -and $wt[0].HasTransform -eq 'true') 'workspace transforms: only the WorkspaceTransforms DCR, one row per table, workspace default flagged'
        $sp = @(Csv $out 'split_tables.csv')
        Check ($sp.Count -eq 1 -and $sp[0].TableName -eq 'CommonSecurityLog_SPLT' -and $sp[0].SourceTable -eq 'CommonSecurityLog' -and $sp[0].SourceTableListed -eq 'true') 'split tables: _SPLT table and its source table'
        $sc = @(Csv $out 'sentinel_scope_tables.csv')
        Check ([bool]($sc | Where-Object { $_.TableName -eq 'OfficeActivity' -and $_.ColumnSource -eq 'Tables - List' -and $_.ColumnType -eq 'string' })) 'scope: SentinelScope_CF found in the list response'
        Check ([bool]($sc | Where-Object { $_.TableName -eq 'Syslog' -and $_.ColumnSource -eq 'Tables - Get' })) 'scope: a table the list returned without columns is read by GET'
        Check (-not ($rest | Where-Object { $_.url -match '/tables/(OfficeActivity|Operation)\?' })) 'scope: no per-table GET for a table with columns in the list, or without data'
        $dg = @($lh | Where-Object State -eq 'delegated')
        Check ($dg.Count -eq 1 -and $dg[0].ManagedByTenantId -eq '83abe5cd-bcc3-441a-bd86-e6a75360cecc' -and $dg[0].Roles -eq 'Reader; User Access Administrator' -and $dg[0].EligibleRoles -eq 'Owner') 'Lighthouse: managing tenant and role names'
        Check (-not (Select-String -Path (Join-Path $out 'lighthouse.csv') -Pattern 'Support User' -Quiet)) 'Lighthouse: principal names are not written'
        Check ([bool]($lh | Where-Object State -eq 'none')) 'Lighthouse: a subscription with no delegation says none'
        Check (-not ($rest | Where-Object { $_.url -match 'registrationAssignments' -and $_.url -notmatch 'expandRegistrationDefinition=true' })) 'Lighthouse: registration definitions expanded on every call'
        if ($scenario -eq 'happy-urlparams') {
            Check ($wm.Count -eq 1 -and $wm[0].State -eq 'none') 'workspace manager: Not Found = none (and no read error, checked below)'
        } else {
            Check ([bool]($wm | Where-Object { $_.State -eq 'configured' -and $_.Mode -eq 'Enabled' }) -and [bool]($wm | Where-Object { $_.State -eq 'member' -and $_.TargetWorkspaceTenantId -eq 'f676d436-8d16-42db-81b7-ab578e110ccd' })) 'workspace manager: configuration and its members'
        }
        $std = @(Csv $out 'logic_apps_standard.csv')
        Check ($std.Count -eq 1 -and $std[0].State -eq 'found' -and $std[0].Kind -eq 'functionapp,workflowapp') 'Standard Logic Apps listed'
    }

    $errs = Csv $out 'read_errors.csv'
    if ($scenario -eq 'denied') {
        Check ([bool]($errs | Where-Object { $_.Area -eq 'sentinel_onboarding' -and $_.FailureClass -eq '403' -and $_.SuggestedRole -like 'Microsoft Sentinel Reader*' })) 'denied: 403 recorded with the role to grant'
        Check ($sum.areas.connector_health.status -eq 'table-absent') 'denied: missing SentinelHealth = table-absent, not failure'
        Check ($sum.areas.agents.status -eq 'partial') 'denied: 200 with error property = partial'
        Check ($sum.areas.dcr_associations.status -eq 'ok' -and $sum.areas.dcr_associations.note -like '*insightresources*') 'denied: Resource Graph table-name fallback used'
        Check (-not ($errs | Where-Object Area -eq 'dcr_associations')) 'denied: superseded error for the first table spelling removed'
        Check ([bool](@($console | Where-Object { "$_" -match 'were not read' }).Count)) 'denied: console lists what could not be read'
        Check ($sum.areas.workspace.note -ne $null) 'denied: workspace area still reported'
    } else {
        Check ($errs.Count -eq 0) "no read errors in $scenario (got $($errs.Count))"
        Check ($sum.areas.connector_health.status -eq 'ok') 'connector health read'
    }
}

$lines.Add('')
$lines.Add("passed=$($script:passed) failed=$($script:failed)")
$lines | Set-Content -Path (Join-Path $here 'test-results.txt')
$lines | ForEach-Object { Write-Host $_ }
if ($script:failed -gt 0) { exit 1 }
