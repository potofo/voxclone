@description('PostgreSQL Flexible Server name (3-63 chars).')
param serverName string

@description('Location.')
param location string = resourceGroup().location

@description('Administrator login.')
param adminLogin string

@secure()
@description('Administrator password.')
param adminPassword string

@description('Compute SKU name (e.g. Standard_B1ms, Standard_D2ds_v4).')
param skuName string = 'Standard_B1ms'

@description('Compute SKU tier.')
@allowed(['Burstable', 'GeneralPurpose', 'MemoryOptimized'])
param skuTier string = 'Burstable'

@description('PostgreSQL version.')
@allowed(['14', '15', '16'])
param postgresVersion string = '16'

@description('Backup retention in days for point-in-time restore.')
@minValue(7)
@maxValue(35)
param backupRetentionDays int = 7

@description('Storage size (GiB).')
@minValue(32)
param storageSizeGB int = 32

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: serverName
  location: location
  sku: { name: skuName, tier: skuTier }
  properties: {
    version: postgresVersion
    administratorLogin: adminLogin
    administratorLoginPassword: adminPassword
    storage: { storageSizeGB: storageSizeGB }
    backup: {
      backupRetentionDays: backupRetentionDays
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
  }
}

resource db 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: pg
  name: 'qwen3'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

resource allowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = {
  parent: pg
  name: 'allow-azure-services'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

output fqdn string = pg.properties.fullyQualifiedDomainName
output databaseName string = db.name
output serverId string = pg.id
