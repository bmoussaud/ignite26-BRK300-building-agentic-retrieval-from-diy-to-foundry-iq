// Can also be applied independently to an existing demo without redeploying the portal or agents.
targetScope = 'resourceGroup'

param environmentName string
param location string
param deployWebApp bool = true

var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
var storageBlobDataContributorRoleId = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'

resource storage 'Microsoft.Storage/storageAccounts@2025-01-01' existing = {
  name: 'st${resourceToken}'
}

resource corpus 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-01-01' existing = {
  name: '${storage.name}/default/cocoarynth'
}

resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = if (deployWebApp) {
  name: 'id-kb-${resourceToken}'
}

resource perimeter 'Microsoft.Network/networkSecurityPerimeters@2024-07-01' = {
  name: 'nsp-kb-${resourceToken}'
  location: location
  tags: {
    'azd-env-name': environmentName
  }
  properties: {}
}

resource profile 'Microsoft.Network/networkSecurityPerimeters/profiles@2024-07-01' = {
  parent: perimeter
  name: 'corpus'
  properties: {}
}

resource subscriptionAccess 'Microsoft.Network/networkSecurityPerimeters/profiles/accessRules@2024-07-01' = {
  parent: profile
  name: 'subscription-identities'
  properties: {
    direction: 'Inbound'
    subscriptions: [
      { id: subscription().id }
    ]
  }
}

resource storageAssociation 'Microsoft.Network/networkSecurityPerimeters/resourceAssociations@2024-07-01' = {
  parent: perimeter
  name: 'storage'
  properties: {
    accessMode: 'Enforced'
    privateLinkResource: { id: storage.id }
    profile: { id: profile.id }
  }
  dependsOn: [
    subscriptionAccess
  ]
}

resource appCorpusContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployWebApp) {
  scope: corpus
  name: guid(corpus.id, appIdentity.id, storageBlobDataContributorRoleId)
  properties: {
    principalId: appIdentity!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobDataContributorRoleId)
  }
}
