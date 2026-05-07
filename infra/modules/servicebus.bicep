@description('Service Bus namespace name (globally unique).')
@minLength(6)
@maxLength(50)
param namespaceName string

@description('Queue name. Defaults to ``tts-jobs``.')
param queueName string = 'tts-jobs'

@description('Location.')
param location string = resourceGroup().location

resource ns 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: namespaceName
  location: location
  sku: { name: 'Standard', tier: 'Standard' }
  properties: {
    minimumTlsVersion: '1.2'
  }
}

resource queue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: ns
  name: queueName
  properties: {
    lockDuration: 'PT5M'
    maxDeliveryCount: 3
    defaultMessageTimeToLive: 'PT1H'
    deadLetteringOnMessageExpiration: true
    requiresDuplicateDetection: false
    requiresSession: false
  }
}

resource policy 'Microsoft.ServiceBus/namespaces/AuthorizationRules@2022-10-01-preview' = {
  parent: ns
  name: 'RootManageSharedAccessKey'
  properties: { rights: ['Listen', 'Send', 'Manage'] }
}

output namespaceName string = ns.name
output namespaceId string = ns.id
output queueName string = queue.name
#disable-next-line outputs-should-not-contain-secrets
output sharedAccessKeyName string = policy.name
