@description('Event Hub name')
param eventHubName string
param location string = resourceGroup().location
output hubName string = eventHubName
output where string = location
