@description('Globally unique ACR name (lowercase alphanumeric, 5-50 chars).')
@minLength(5)
@maxLength(50)
param registryName string

@description('Location.')
param location string = resourceGroup().location

@description('SKU tier for the registry.')
@allowed(['Basic', 'Standard', 'Premium'])
param sku string = 'Standard'

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  sku: { name: sku }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
  }
}

output id string = acr.id
output name string = acr.name
output loginServer string = acr.properties.loginServer
