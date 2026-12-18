targetScope = 'resourceGroup'

param environmentName string
param location string
param tags object
param searchSku string
param searchLocation string = location
param principalId string
param indexAgentPrincipalIds string[] = []
param kbAgentPrincipalIds string[] = []
param routerPrincipalId string = ''
@description('Deploy the portal as a Container App, with its user-assigned identity. Local demos don\'t need it.')
param deployWebApp bool = true
param webImage string = ''

param chatDeployment object = {
  name: 'gpt-5.5'
  model: 'gpt-5.5'
  version: '2026-04-24'
  // Thousands of tokens per minute. The DIY reranking step alone sends about 20K tokens per call.
  capacity: 1000
}
param embeddingDeployment object = {
  name: 'text-embedding-3-large'
  model: 'text-embedding-3-large'
  version: '1'
  capacity: 30
}
// Preview decision model for typed judgments (scores, choices, yes/no) instead of generated text.
param decisionDeployment object = {
  name: 'decision-1'
  model: 'Microsoft-Decision-1'
  version: '1'
  sku: 'DataZoneStandard'
  // Requests per minute. The DIY steps make one batched call per rerank and one per routing decision.
  capacity: 250
}

var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
// A search service can't change region or move to or from Serverless, so those services get their own name.
var isServerlessSearch = searchSku == 'serverless'
var searchResourceToken = searchLocation == location && !isServerlessSearch
  ? resourceToken
  : toLower(uniqueString(subscription().id, environmentName, searchLocation, searchSku))
var searchServiceContributorRoleId = '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
var searchIndexDataContributorRoleId = '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
var cognitiveServicesUserRoleId = 'a97b65f3-24c7-4388-baec-2e87135dc908'
var acrPullRoleId = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var storageBlobDataOwnerRoleId = 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
var storageBlobDataReaderRoleId = '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1'
var azureAiUserRoleId = '53ca6127-db72-4b80-b1b0-d745d6d5456d'
var azureAiProjectManagerRoleId = 'eadc314b-1a2d-4efa-be10-5d325db5065e'

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: 'log-${resourceToken}'
  location: location
  tags: tags
  properties: {
    retentionInDays: 30
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
    sku: {
      name: 'PerGB2018'
    }
  }
}

resource containerEnvironment 'Microsoft.App/managedEnvironments@2026-07-01' = if (deployWebApp) {
  name: 'cae-express-${resourceToken}'
  location: location
  tags: tags
  properties: {
    environmentMode: 'Express'
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'cr${resourceToken}'
  location: location
  tags: tags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
  }
}

resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (deployWebApp) {
  name: 'id-kb-${resourceToken}'
  location: location
  tags: tags
}

resource aiAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'ai-${resourceToken}'
  location: location
  tags: tags
  kind: 'AIServices'
  identity: {
    type: 'SystemAssigned'
  }
  sku: {
    name: 'S0'
  }
  properties: {
    allowProjectManagement: true
    customSubDomainName: 'ai-${resourceToken}'
    disableLocalAuth: false
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      defaultAction: 'Allow'
      virtualNetworkRules: []
      ipRules: []
    }
  }

  resource chat 'deployments' = {
    name: chatDeployment.name
    sku: {
      name: 'GlobalStandard'
      capacity: chatDeployment.capacity
    }
    properties: {
      model: {
        format: 'OpenAI'
        name: chatDeployment.model
        version: chatDeployment.version
      }
    }
  }

  resource embedding 'deployments' = {
    name: embeddingDeployment.name
    dependsOn: [
      chat
    ]
    sku: {
      name: 'GlobalStandard'
      capacity: embeddingDeployment.capacity
    }
    properties: {
      model: {
        format: 'OpenAI'
        name: embeddingDeployment.model
        version: embeddingDeployment.version
      }
    }
  }

  resource decision 'deployments' = {
    name: decisionDeployment.name
    dependsOn: [
      embedding
    ]
    sku: {
      name: decisionDeployment.sku
      capacity: decisionDeployment.capacity
    }
    properties: {
      model: {
        format: 'Microsoft'
        name: decisionDeployment.model
        version: decisionDeployment.version
      }
    }
  }

  resource project 'projects' = {
    name: 'proj-${resourceToken}'
    location: location
    identity: {
      type: 'SystemAssigned'
    }
    properties: {
      displayName: 'Agentic retrieval: DIY to Foundry IQ'
      description: 'Hosted agents for the DIY agentic retrieval steps'
    }
    dependsOn: [
      decision
    ]
  }
}

resource provisionerAzureAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: aiAccount::project
  name: guid(aiAccount::project.id, principalId, azureAiUserRoleId)
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiUserRoleId)
  }
}

resource provisionerAzureAiProjectManager 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: aiAccount::project
  name: guid(aiAccount::project.id, principalId, azureAiProjectManagerRoleId)
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiProjectManagerRoleId)
  }
}

resource search 'Microsoft.Search/searchServices@2026-09-01-preview' = {
  name: 'srch-${searchResourceToken}'
  location: searchLocation
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  sku: {
    name: searchSku
  }
  properties: union(
    {
      authOptions: {
        aadOrApiKey: {
          aadAuthFailureMode: 'http401WithBearerChallenge'
        }
      }
      disableLocalAuth: false
      // Microsoft Retriever 1 and the agentic query type have no free tier.
      knowledgeRetrieval: 'standard'
      publicNetworkAccess: 'Enabled'
      semanticSearch: 'standard'
    },
    // Serverless scales automatically, so it has no hosting mode, partitions, or replicas.
    isServerlessSearch
      ? {}
      : {
          hostingMode: 'Default'
          partitionCount: 1
          replicaCount: 1
        }
  )
}

resource storage 'Microsoft.Storage/storageAccounts@2025-01-01' = {
  name: 'st${resourceToken}'
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    publicNetworkAccess: 'Disabled'
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2025-01-01' = {
  parent: storage
  name: 'default'

  // Every Cocoarynth PDF, and the images Content Understanding extracts from them.
  resource cocoarynthContainer 'containers' = {
    name: 'cocoarynth'
    properties: {
      publicAccess: 'None'
    }
  }

  resource cocoarynthImagesContainer 'containers' = {
    name: 'cocoarynth-images'
    properties: {
      publicAccess: 'None'
    }
  }
}

module agentAccess './agent-access.bicep' = {
  name: 'agent-access'
  params: {
    searchName: search.name
    accountName: aiAccount.name
    projectName: aiAccount::project.name
    appPrincipalId: deployWebApp ? appIdentity!.properties.principalId : ''
    indexAgentPrincipalIds: indexAgentPrincipalIds
    kbAgentPrincipalIds: kbAgentPrincipalIds
    routerPrincipalId: routerPrincipalId
  }
}

resource appSearchServiceContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployWebApp) {
  scope: search
  name: guid(search.id, appIdentity.id, searchServiceContributorRoleId)
  properties: {
    principalId: appIdentity!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchServiceContributorRoleId)
  }
}

resource appSearchIndexDataContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployWebApp) {
  scope: search
  name: guid(search.id, appIdentity.id, searchIndexDataContributorRoleId)
  properties: {
    principalId: appIdentity!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataContributorRoleId)
  }
}

resource provisionerSearchServiceContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: search
  name: guid(search.id, principalId, searchServiceContributorRoleId)
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchServiceContributorRoleId)
  }
}

resource provisionerSearchIndexDataContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: search
  name: guid(search.id, principalId, searchIndexDataContributorRoleId)
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataContributorRoleId)
  }
}

resource searchModelUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: aiAccount
  name: guid(aiAccount.id, search.id, cognitiveServicesUserRoleId)
  properties: {
    principalId: search.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRoleId)
  }
}

resource searchStorageBlobContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, search.id, storageBlobDataOwnerRoleId)
  properties: {
    principalId: search.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobDataOwnerRoleId)
  }
}

resource provisionerStorageBlobContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, principalId, storageBlobDataOwnerRoleId)
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobDataOwnerRoleId)
  }
}

resource appStorageBlobReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployWebApp) {
  scope: storage
  name: guid(storage.id, appIdentity.id, storageBlobDataReaderRoleId)
  properties: {
    principalId: appIdentity!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobDataReaderRoleId)
  }
}

module storageAccess './storage-access.bicep' = {
  name: 'storage-access'
  params: {
    environmentName: environmentName
    location: location
    deployWebApp: deployWebApp
  }
  dependsOn: [
    blobService::cocoarynthContainer
    appIdentity
  ]
}

resource appRegistryPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployWebApp) {
  scope: registry
  name: guid(registry.id, appIdentity.id, acrPullRoleId)
  properties: {
    principalId: appIdentity!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRoleId)
  }
}

resource web 'Microsoft.App/containerApps@2026-07-01' = if (deployWebApp) {
  name: 'ca-kb-express-${resourceToken}'
  location: location
  tags: union(tags, {
    'azd-service-name': 'web'
  })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${appIdentity.id}': {}
    }
  }
  properties: {
    environmentId: containerEnvironment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
      }
      registries: [
        {
          server: registry.properties.loginServer
          identity: appIdentity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: empty(webImage) ? 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest' : webImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'RUNNING_IN_PRODUCTION'
              value: 'true'
            }
            {
              name: 'AZURE_CLIENT_ID'
              value: appIdentity!.properties.clientId
            }
            {
              name: 'DIY_AGENT_MODE'
              value: 'auto'
            }
            {
              name: 'AZURE_AI_PROJECT_ENDPOINT'
              value: aiAccount::project.properties.endpoints['AI Foundry API']
            }
            {
              name: 'FOUNDRY_IQ_SEARCH_ENDPOINT'
              value: 'https://${search.name}.search.windows.net'
            }
            {
              name: 'AZURE_STORAGE_ACCOUNT_NAME'
              value: storage.name
            }
            {
              name: 'AZURE_OPENAI_ENDPOINT'
              value: 'https://${aiAccount.name}.openai.azure.com'
            }
            {
              name: 'AZURE_OPENAI_CHAT_DEPLOYMENT'
              value: chatDeployment.name
            }
            {
              name: 'AZURE_OPENAI_CHAT_MODEL'
              value: chatDeployment.model
            }
            {
              name: 'AZURE_CONTENT_UNDERSTANDING_DEPLOYMENT'
              value: chatDeployment.name
            }
            {
              name: 'AZURE_CONTENT_UNDERSTANDING_MODEL'
              value: chatDeployment.model
            }
            {
              name: 'AZURE_OPENAI_EMBEDDING_DEPLOYMENT'
              value: embeddingDeployment.name
            }
            {
              name: 'AZURE_OPENAI_EMBEDDING_MODEL'
              value: embeddingDeployment.model
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 4
        rules: [
          {
            name: 'http-scaling'
            http: {
              metadata: {
                concurrentRequests: '30'
              }
            }
          }
        ]
      }
    }
  }
  dependsOn: [
    appRegistryPull
    appSearchServiceContributor
    appSearchIndexDataContributor
    searchModelUser
    aiAccount::chat
    aiAccount::embedding
  ]
}

output containerAppName string = deployWebApp ? web!.name : ''
output containerEnvironmentId string = deployWebApp ? containerEnvironment.id : ''
output containerRegistryName string = registry.name
output appIdentityId string = deployWebApp ? appIdentity.id : ''
output appIdentityClientId string = deployWebApp ? appIdentity!.properties.clientId : ''
output containerRegistryEndpoint string = registry.properties.loginServer
output searchEndpoint string = 'https://${search.name}.search.windows.net'
output openAiEndpoint string = 'https://${aiAccount.name}.openai.azure.com'
output foundryEndpoint string = 'https://${aiAccount.name}.services.ai.azure.com'
output aiAccountName string = aiAccount.name
output aiProjectName string = aiAccount::project.name
output aiProjectId string = aiAccount::project.id
output aiProjectEndpoint string = aiAccount::project.properties.endpoints['AI Foundry API']
output chatDeploymentName string = chatDeployment.name
output decisionDeploymentName string = aiAccount::decision.name
output contentUnderstandingDeploymentName string = chatDeployment.name
output contentUnderstandingModelName string = chatDeployment.model
output storageAccountName string = storage.name
output storageAccountId string = storage.id
output webUri string = deployWebApp ? 'https://${web!.properties.configuration.ingress.fqdn}' : ''
