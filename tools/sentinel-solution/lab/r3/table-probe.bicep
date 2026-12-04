// Round 3 probe: does an explicit PUT of a Microsoft table on a brand-new Sentinel workspace let a DCR that writes to it
// deploy on the first run? withTables false is the control (expected: InvalidOutputTable).
param location string = resourceGroup().location
param withTables bool = true
param tableNames array = [
  'CommonSecurityLog'
  'SecurityEvent'
  'Syslog'
  'AWSCloudTrail'
  'AWSVPCFlow'
  'ASimAuthenticationEventLogs'
  'ASimAlertEventLogs'
  'ASimNetworkSessionLogs'
]
var ws = 'r3probe-${uniqueString(resourceGroup().id)}'
resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: ws
  location: location
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}
resource onboarding 'Microsoft.SecurityInsights/onboardingStates@2024-03-01' = {
  scope: workspace
  name: 'default'
  properties: {}
}
resource tables 'Microsoft.OperationalInsights/workspaces/tables@2023-09-01' = [for t in tableNames: if (withTables) {
  parent: workspace
  name: t
  properties: {}
  dependsOn: [ onboarding ]
}]
resource dce 'Microsoft.Insights/dataCollectionEndpoints@2023-03-11' = {
  name: 'r3probe-dce'
  location: location
  properties: {}
}
resource dcr 'Microsoft.Insights/dataCollectionRules@2023-03-11' = {
  name: 'r3probe-dcr'
  location: location
  properties: {
    dataCollectionEndpointId: dce.id
    streamDeclarations: { 'Custom-In': { columns: [ { name: 'TimeGenerated', type: 'datetime' }, { name: 'Message', type: 'string' } ] } }
    destinations: { logAnalytics: [ { workspaceResourceId: workspace.id, name: 'la' } ] }
    dataFlows: [for t in tableNames: {
      streams: [ 'Custom-In' ]
      destinations: [ 'la' ]
      transformKql: startsWith(t, 'ASim') ? 'source | where false | extend EventVendor = "x"' : (t == 'CommonSecurityLog' ? 'source | project TimeGenerated, Message' : (t == 'Syslog' ? 'source | project TimeGenerated, SyslogMessage = Message' : (t == 'SecurityEvent' ? 'source | project TimeGenerated, EventData = Message' : 'source | where false | project TimeGenerated')))
      outputStream: 'Microsoft-${t}'
    }]
  }
  dependsOn: [ tables, onboarding ]
}
