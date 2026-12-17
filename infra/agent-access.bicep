// Deploy separately after azd has created the agent identities, without re-ingesting the corpus.
param searchName string
param accountName string
param projectName string
param appPrincipalId string
param indexAgentPrincipalIds string[]
param kbAgentPrincipalIds string[]
param routerPrincipalId string

var searchIndexDataReaderRoleId = '1407120a-92aa-4202-b7e9-c0e197c71c8f'
var azureAiUserRoleId = '53ca6127-db72-4b80-b1b0-d745d6d5456d'
var readerRoleId = 'acdd72a7-3385-48ef-bd42-f606fba81ae7'
var agentPrincipalIds = filter(union(indexAgentPrincipalIds, kbAgentPrincipalIds, [routerPrincipalId]), id => !empty(id))

resource search 'Microsoft.Search/searchServices@2026-09-01-preview' existing = {
  name: searchName
}

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: accountName
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = {
  parent: account
  name: projectName
}

// These agents also read the knowledge base definition before retrieving.
resource kbDefinitionReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for id in filter(kbAgentPrincipalIds, id => !empty(id)): {
  scope: search
  name: guid(search.id, id, readerRoleId)
  properties: {
    principalId: id
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', readerRoleId)
  }
}]

// Only the classifier calls the account-level Decision endpoint.
resource routerModelUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(routerPrincipalId)) {
  scope: account
  name: guid(account.id, routerPrincipalId, azureAiUserRoleId)
  properties: {
    principalId: routerPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiUserRoleId)
  }
}

resource hostedAgentReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for id in agentPrincipalIds: {
  scope: search
  name: guid(search.id, id, searchIndexDataReaderRoleId)
  properties: {
    principalId: id
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataReaderRoleId)
  }
}]

resource appAzureAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(appPrincipalId)) {
  scope: project
  name: guid(project.id, appPrincipalId, azureAiUserRoleId)
  properties: {
    principalId: appPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiUserRoleId)
  }
}
