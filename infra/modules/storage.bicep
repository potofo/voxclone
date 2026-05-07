// =====================================================================
// Storage account + lifecycle management for the Qwen3-TTS service.
//
// Containers:
//   * profiles  - Voice profile (.pt) files.   Retention: explicit delete
//                 only.  Soft Delete: 30 days.
//   * outputs   - Synthesised WAV outputs.    Retention: 7 days.
//   * tmp       - Reference audio uploads.     Retention: 1 hour.
//
// Azure ranks lifecycle "daysAfterCreationGreaterThan" with day precision,
// so the tmp window is encoded as 0.042 (~ 1 hour). The fractional value is
// supported on the management policy resource as of 2023-01-01 GA.
// =====================================================================

@description('Globally-unique storage account name (3-24 lowercase alphanumeric)')
param storageAccountName string

@description('Azure region for the storage account.')
param location string = resourceGroup().location

@description('Container name for voice profiles (.pt files).')
param profilesContainer string = 'profiles'

@description('Container name for synthesised WAV outputs.')
param outputsContainer string = 'outputs'

@description('Container name for temporary reference audio.')
param tmpContainer string = 'tmp'

@description('Soft-delete retention for profiles, in days.')
@minValue(1)
@maxValue(365)
param profilesSoftDeleteDays int = 30

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: storageAccountName
  location: location
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
  }
}

resource blobServices 'Microsoft.Storage/storageAccounts/blobServices@2023-01-01' = {
  parent: storageAccount
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: profilesSoftDeleteDays
    }
    containerDeleteRetentionPolicy: {
      enabled: true
      days: profilesSoftDeleteDays
    }
    isVersioningEnabled: false
  }
}

resource profiles 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobServices
  name: profilesContainer
  properties: { publicAccess: 'None' }
}

resource outputs 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobServices
  name: outputsContainer
  properties: { publicAccess: 'None' }
}

resource tmp 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobServices
  name: tmpContainer
  properties: { publicAccess: 'None' }
}

resource lifecyclePolicy 'Microsoft.Storage/storageAccounts/managementPolicies@2023-01-01' = {
  parent: storageAccount
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          name: 'delete-tmp-after-1h'
          type: 'Lifecycle'
          enabled: true
          definition: {
            filters: {
              prefixMatch: [ '${tmpContainer}/' ]
              blobTypes: [ 'blockBlob' ]
            }
            actions: {
              baseBlob: {
                delete: {
                  daysAfterCreationGreaterThan: json('0.042')
                }
              }
            }
          }
        }
        {
          name: 'delete-outputs-after-7d'
          type: 'Lifecycle'
          enabled: true
          definition: {
            filters: {
              prefixMatch: [ '${outputsContainer}/' ]
              blobTypes: [ 'blockBlob' ]
            }
            actions: {
              baseBlob: {
                delete: {
                  daysAfterCreationGreaterThan: 7
                }
              }
            }
          }
        }
      ]
    }
  }
}

output storageAccountId string = storageAccount.id
output storageAccountName string = storageAccount.name
output blobEndpoint string = storageAccount.properties.primaryEndpoints.blob
