targetScope = 'resourceGroup'

param location string
param environmentId string
param identityId string
param clientId string
param registry string
param storageAccount string
param runId string
param checkOnly bool
param corpusDigest string
param tokenDigest string
param expiresAt int

resource ingestion 'Microsoft.App/containerApps@2026-07-01' = {
  name: 'ca-ingest-${take(runId, 20)}'
  location: location
  tags: {
    'ingestion-run': runId
    'ingestion-storage': storageAccount
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identityId}': {}
    }
  }
  properties: {
    environmentId: environmentId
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
          server: registry
          identity: identityId
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'ingestion'
          image: '${registry}/cocoarynth-ingestion:${runId}'
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            { name: 'AZURE_CLIENT_ID', value: clientId }
            { name: 'AZURE_STORAGE_ACCOUNT_NAME', value: storageAccount }
            { name: 'INGESTION_CHECK_ONLY', value: checkOnly ? 'true' : 'false' }
            { name: 'INGESTION_CORPUS_DIGEST', value: corpusDigest }
            { name: 'INGESTION_TOKEN_DIGEST', value: tokenDigest }
            { name: 'INGESTION_EXPIRES_AT', value: string(expiresAt) }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'http-scaling'
            http: {
              metadata: { concurrentRequests: '1' }
            }
          }
        ]
      }
    }
  }
}

output fqdn string = ingestion.properties.configuration.ingress.fqdn
