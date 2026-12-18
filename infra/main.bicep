targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name of the azd environment.')
param environmentName string

@description('Primary Azure region for all resources.')
param location string

@description('Foundry IQ search service SKU.')
@allowed([
  'basic'
  'standard'
  'standard2'
  'standard3'
  'serverless'
])
param searchSku string = 'serverless'

@description('Region for the Foundry IQ search service. It defaults to a region with Microsoft Retriever 1 and agentic search, which can differ from the region of the models.')
param searchLocation string = 'westcentralus'

@description('Principal that provisions resources and runs ingestion. Passing it explicitly lets azd redeploy role assignments when the deploying identity changes.')
param principalId string = ''

@description('Hosted agent identities populated by azd after the agents are deployed.')
param indexAgentPrincipalIds string[] = []
param kbAgentPrincipalIds string[] = []
param routerPrincipalId string = ''

@description('Deploy the portal as a Container App. Set DEPLOY_WEB_APP=false to provision only what the local demos need.')
param deployWebApp bool = true
param webImage string = ''

var tags = {
  'azd-env-name': environmentName
}

resource resourceGroup 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module resources './resources.bicep' = {
  scope: resourceGroup
  params: {
    environmentName: environmentName
    location: location
    principalId: empty(principalId) ? deployer().objectId : principalId
    indexAgentPrincipalIds: indexAgentPrincipalIds
    kbAgentPrincipalIds: kbAgentPrincipalIds
    routerPrincipalId: routerPrincipalId
    searchSku: searchSku
    searchLocation: searchLocation
    deployWebApp: deployWebApp
    webImage: webImage
    tags: tags
  }
}

output AZURE_RESOURCE_GROUP string = resourceGroup.name
output AZURE_LOCATION string = location
output AZURE_CONTAINER_APP_NAME string = resources.outputs.containerAppName
output AZURE_CONTAINER_ENVIRONMENT_ID string = resources.outputs.containerEnvironmentId
output AZURE_CONTAINER_REGISTRY_NAME string = resources.outputs.containerRegistryName
output AZURE_APP_IDENTITY_ID string = resources.outputs.appIdentityId
output AZURE_APP_IDENTITY_CLIENT_ID string = resources.outputs.appIdentityClientId
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = resources.outputs.containerRegistryEndpoint
output FOUNDRY_IQ_SEARCH_ENDPOINT string = resources.outputs.searchEndpoint
output AZURE_OPENAI_ENDPOINT string = resources.outputs.openAiEndpoint
output AZURE_AI_FOUNDRY_ENDPOINT string = resources.outputs.foundryEndpoint
output AZURE_AI_ACCOUNT_NAME string = resources.outputs.aiAccountName
output AZURE_AI_PROJECT_NAME string = resources.outputs.aiProjectName
output AZURE_AI_PROJECT_ID string = resources.outputs.aiProjectId
output AZURE_AI_PROJECT_ENDPOINT string = resources.outputs.aiProjectEndpoint
output FOUNDRY_PROJECT_ENDPOINT string = resources.outputs.aiProjectEndpoint
output FOUNDRY_MODEL_DEPLOYMENT_NAME string = resources.outputs.chatDeploymentName
output FOUNDRY_DECISION_DEPLOYMENT_NAME string = resources.outputs.decisionDeploymentName
output AZURE_TENANT_ID string = tenant().tenantId
output AZURE_CONTENT_UNDERSTANDING_DEPLOYMENT string = resources.outputs.contentUnderstandingDeploymentName
output AZURE_CONTENT_UNDERSTANDING_MODEL string = resources.outputs.contentUnderstandingModelName
output AZURE_STORAGE_ACCOUNT_NAME string = resources.outputs.storageAccountName
output AZURE_STORAGE_ACCOUNT_ID string = resources.outputs.storageAccountId
output SERVICE_WEB_URI string = resources.outputs.webUri
