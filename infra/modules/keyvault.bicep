@description('Key Vault name (3-24 chars, lowercase + digits + dashes).')
@minLength(3)
@maxLength(24)
param keyVaultName string

@description('Location.')
param location string = resourceGroup().location

@description('Map of secret name → value.  Values are written via deploy-time secrets and never echoed back to outputs.')
@secure()
param secrets object

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 30
    enablePurgeProtection: true
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      defaultAction: 'Allow'
      bypass: 'AzureServices'
    }
  }
}

@batchSize(1)
resource secret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = [
  for entry in items(secrets): {
    parent: vault
    name: entry.key
    properties: { value: entry.value }
  }
]

output keyVaultName string = vault.name
output keyVaultId string = vault.id
output vaultUri string = vault.properties.vaultUri
