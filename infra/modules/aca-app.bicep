// Generic Container Apps app module supporting either HTTP-scaled CPU
// workloads or KEDA Service-Bus-scaled GPU workloads (Requirements 9.5-9.8).

@description('App name.')
param appName string

@description('Location.')
param location string = resourceGroup().location

@description('Managed Environment resource id.')
param environmentId string

@description('Container image (fully qualified, e.g. registry/repo:tag).')
param image string

@description('Workload profile to schedule on.')
@allowed(['Consumption', 'Consumption-GPU'])
param workloadProfileName string = 'Consumption'

@description('CPU allocation in cores (e.g. 0.25, 0.5, 1.0).')
param cpu string = '0.5'

@description('Memory allocation (e.g. 1.0Gi).')
param memory string = '1.0Gi'

@description('Minimum replica count.')
@minValue(0)
param minReplicas int = 0

@description('Maximum replica count.')
@minValue(1)
param maxReplicas int = 10

@description('Container port the app listens on.')
param targetPort int = 8000

@description('Whether the app is exposed externally to the public internet.')
param external bool = false

@description('Scaling rule type.')
@allowed(['http', 'servicebus'])
param scaleType string = 'http'

@description('HTTP scaler concurrent-request target (only for scaleType=http).')
param httpConcurrentRequests int = 50

@description('Service Bus queue name (only for scaleType=servicebus).')
param serviceBusQueueName string = ''

@description('Service Bus namespace name (only for scaleType=servicebus).')
param serviceBusNamespace string = ''

@description('Plain environment variables.')
param envVars array = []

@description('Key Vault-backed secret references: [{name, secretName}].')
param secretRefs array = []

@description('Key Vault name to source secret references from.')
param keyVaultName string

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

var keyVaultUri = kv.properties.vaultUri

var secretsForApp = [
  for ref in secretRefs: {
    name: toLower(ref.name)
    keyVaultUrl: '${keyVaultUri}secrets/${ref.secretName}'
    identity: 'system'
  }
]

var envFromSecrets = [
  for ref in secretRefs: {
    name: ref.name
    secretRef: toLower(ref.name)
  }
]

var allEnv = concat(envVars, envFromSecrets)

var httpRule = {
  name: 'http-scaler'
  http: {
    metadata: { concurrentRequests: string(httpConcurrentRequests) }
  }
}

var serviceBusRule = {
  name: 'servicebus-queue'
  custom: {
    type: 'azure-servicebus'
    metadata: {
      queueName: serviceBusQueueName
      namespace: serviceBusNamespace
      messageCount: '1'
    }
    identity: 'system'
  }
}

var rules = scaleType == 'http' ? [httpRule] : [serviceBusRule]

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: appName
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    managedEnvironmentId: environmentId
    workloadProfileName: workloadProfileName
    configuration: {
      ingress: {
        external: external
        targetPort: targetPort
        transport: 'auto'
        traffic: [{ latestRevision: true, weight: 100 }]
      }
      secrets: secretsForApp
      activeRevisionsMode: 'Single'
    }
    template: {
      containers: [
        {
          name: appName
          image: image
          resources: { cpu: json(cpu), memory: memory }
          env: allEnv
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: rules
      }
    }
  }
}

output id string = app.id
output fqdn string = app.properties.configuration.ingress.fqdn
output principalId string = app.identity.principalId
