"""Lab only. Creates the Sentinel content that makes every dependency path in the kit measurable on the seeded workspace:
a workspace parser over the REAL Fortinet CEF, enabled rules that read a table directly / through that parser / through
Microsoft's built-in _Im_NetworkSession / through a watchlist, one disabled rule, hunting queries, a watchlist, an automation
rule whose only action is a label, a summary rule on the Basic table, and a data export of the Analytics custom table.
Every name starts with "Kit seed" or kitseed so teardown.sh can find it.

    python3 -I seed_content.py <subscriptionId> <resourceGroup> <workspaceName> <manifest.json>
"""
import json
import subprocess
import sys
import tempfile

sub, rg, ws, manifest_path = sys.argv[1:5]
WS = f'https://management.azure.com/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/workspaces/{ws}'
SI = WS + '/providers/Microsoft.SecurityInsights'
manifest = []


def put(url, body, what):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump(body, f)
    p = subprocess.run(['az', 'rest', '--method', 'put', '--url', url, '--body', '@' + f.name, '-o', 'none', '--only-show-errors'], capture_output=True, text=True)
    ok = p.returncode == 0
    manifest.append({'what': what, 'url': url.split('?')[0], 'ok': ok, 'error': '' if ok else p.stderr.strip()[-400:]})
    print(('created ' if ok else 'FAILED  ') + what + ('' if ok else ': ' + p.stderr.strip()[-200:]))
    return ok


# Workspace parser and hunting queries (saved searches)
put(f'{WS}/savedSearches/kitseed-fortinetfw?api-version=2025-07-01', {'properties': {
    'category': 'Kit seed parsers', 'displayName': 'Kit seed - Fortinet firewall parser', 'functionAlias': 'KitFortinetFW', 'version': 2,
    'query': 'CommonSecurityLog\n| where DeviceVendor == "Fortinet"\n| extend Action = DeviceAction, SrcIp = SourceIP, DstIp = DestinationIP'}},
    'workspace function KitFortinetFW (reads real CEF)')
put(f'{WS}/savedSearches/kitseed-hunt-aws-keys?api-version=2025-07-01', {'properties': {
    'category': 'Hunting Queries', 'displayName': 'Kit seed - AWS access key created', 'version': 2,
    'tags': [{'name': 'tactics', 'value': 'Persistence'}],
    'query': 'AWSCloudTrail\n| where EventName == "CreateAccessKey"\n| project TimeGenerated, UserIdentityArn, SourceIpAddress, AWSRegion'}},
    'hunting query on AWSCloudTrail')
put(f'{WS}/savedSearches/kitseed-hunt-app-exports?api-version=2025-07-01', {'properties': {
    'category': 'Hunting Queries', 'displayName': 'Kit seed - bulk exports from the app', 'version': 2,
    'tags': [{'name': 'tactics', 'value': 'Exfiltration'}],
    'query': 'KitAppAudit_CL\n| where Action == "export"\n| summarize Exports = count(), Bytes = sum(Bytes) by UserName'}},
    'hunting query on KitAppAudit_CL')

# Watchlist
put(f'{SI}/watchlists/kitseed_vip?api-version=2025-09-01', {'properties': {
    'displayName': 'Kit seed VIP accounts', 'provider': 'Custom', 'source': 'kitseed_vip.csv', 'itemsSearchKey': 'UserName',
    'contentType': 'text/csv', 'numberOfLinesToSkip': 0, 'rawContent': 'UserName,Role\nkitseed-admin,Domain admin\nkitseed-svc-sql,Service account\n'}},
    'watchlist kitseed_vip')


def rule(rid, name, query, enabled=True, severity='Low'):
    return put(f'{SI}/alertRules/{rid}?api-version=2025-09-01', {'kind': 'Scheduled', 'properties': {
        'displayName': name, 'enabled': enabled, 'severity': severity, 'query': query, 'queryFrequency': 'PT1H', 'queryPeriod': 'PT1H',
        'triggerOperator': 'GreaterThan', 'triggerThreshold': 0, 'suppressionDuration': 'PT1H', 'suppressionEnabled': False,
        'tactics': [], 'description': 'Abstract kit test content. Safe to delete.'}}, f'analytics rule "{name}"' + ('' if enabled else ' (disabled)'))


rule('kitseed-rule-direct', 'Kit seed - Windows failed logon burst',
     'SecurityEvent\n| where EventID == 4625\n| summarize Failures = count() by TargetUserName, IpAddress\n| where Failures > 5')
rule('kitseed-rule-parser', 'Kit seed - Fortinet denies via workspace parser',
     'KitFortinetFW\n| where Action has "deny"\n| summarize Denies = count() by SrcIp\n| where Denies > 50')
rule('kitseed-rule-asim', 'Kit seed - Denied sessions via ASIM',
     '_Im_NetworkSession\n| where EventResult == "Failure"\n| summarize Denied = count() by SrcIpAddr, Dvc\n| where Denied > 20')
rule('kitseed-rule-aws', 'Kit seed - AWS console login failures',
     'AWSCloudTrail\n| where EventName == "ConsoleLogin" and isnotempty(ErrorCode)\n| summarize Failures = count() by UserIdentityArn, SourceIpAddress')
rule('kitseed-rule-watchlist', 'Kit seed - Logons by watchlisted accounts',
     "SecurityEvent\n| where EventID == 4624\n| where TargetUserName in ((_GetWatchlist('kitseed_vip') | project SearchKey))\n| summarize Logons = count() by TargetUserName, Computer")
rule('kitseed-rule-disabled', 'Kit seed - Syslog sudo use',
     'Syslog\n| where ProcessName == "sudo"\n| summarize count() by Computer', enabled=False)

# Automation rule: label only
put(f'{SI}/automationRules/0b0e5eed-0000-4000-8000-000000000001?api-version=2025-09-01', {'properties': {
    'displayName': 'Kit seed - label kit incidents', 'order': 100,
    'triggeringLogic': {'isEnabled': True, 'triggersOn': 'Incidents', 'triggersWhen': 'Created', 'conditions': [
        {'conditionType': 'Property', 'conditionProperties': {'propertyName': 'IncidentTitle', 'operator': 'Contains', 'propertyValues': ['Kit seed']}}]},
    'actions': [{'order': 1, 'actionType': 'ModifyProperties', 'actionConfiguration': {'labels': [{'labelName': 'kitseed'}]}}]}},
    'automation rule (adds a label)')

# Summary rule on the Basic table
put(f'{WS}/summaryLogs/kitseed_debug_hourly?api-version=2025-07-01', {'properties': {
    'ruleType': 'User', 'description': 'Abstract kit test content. Safe to delete.',
    'ruleDefinition': {'query': 'KitDebug_CL | summarize Events = count() by Host, Action', 'binSize': 60, 'destinationTable': 'KitDebugSummary_CL'}}},
    'summary rule on KitDebug_CL (Basic)')

json.dump(manifest, open(manifest_path, 'w'), indent=1)
print(sum(m['ok'] for m in manifest), 'of', len(manifest), 'created')
