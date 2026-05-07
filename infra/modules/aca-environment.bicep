// Container Apps Managed Environment with both CPU and Serverless GPU
// workload profiles (Requirements 9.5-9.8).

@description('Environment name.')
param environmentName string

@description('Location.')
param location string = resourceGroup().location

@description('Log Analytics Customer ID for log shipping.')
param logAnalyticsCustomerId string

@secure()
@description('Log Analytics primary shared key.')
param logAnalyticsSharedKey string

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: environmentName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalyticsCustomerId
        sharedKey: logAnalyticsSharedKey
      }
    }
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
      {
        name: 'Consumption-GPU'
        workloadProfileType: 'Consumption-GPU-NC8as-T4'
      }
    ]
    zoneRedundant: false
  }
}

output environmentId string = env.id
output environmentName string = env.name
output defaultDomain string = env.properties.defaultDomain
