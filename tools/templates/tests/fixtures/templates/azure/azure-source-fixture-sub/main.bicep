targetScope = 'subscription'

@description('Hub identifier')
param hubId string

output done string = hubId
