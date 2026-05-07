// ===========================================================================
// Top-level composition for the Qwen3-TTS service (Requirements 8.1, 9.x).
//
// Subscription-scoped deployment that:
//
// 1. Creates the per-environment resource group.
// 2. Provisions the Log Analytics workspace + Application Insights for cross-
//    component telemetry (Requirement 8.5).
// 3. Provisions ACR, Key Vault, Storage, Service Bus, PostgreSQL, the
//    Container Apps environment, and Front Door + WAF (Requirements 8.1, 9.x).
// 4. Wires three Container Apps (backend, frontend, inference worker) with
//    HTTP / KEDA scalers and Key Vault secret references (Requirements
//    9.5-9.8).
//
// Run with::
//
//     az deployment sub create \
//         --location japaneast \
//         --template-file infra/main.bicep \
//         --parameters infra/parameters/dev.bicepparam
// ===========================================================================

targetScope = 'subscription'

@description('Environment name (dev | stg | prod). Drives naming + scaling.')
@allowed(['dev', 'stg', 'prod'])
param environment string

@description('Resource-group location, e.g. japaneast.')
param location string

@description('Globally-unique base name for all resources (lowercase 3-12 chars).')
@minLength(3)
@maxLength(12)
param baseName string

@description('Container image tags pulled from ACR for each app.')
param backendImageTag string = 'latest'
@description('See backendImageTag.')
param frontendImageTag string = 'latest'
@description('See backendImageTag.')
param inferenceImageTag string = 'latest'

@description('PostgreSQL administrator login.')
param postgresAdminLogin string = 'qwen3admin'

@secure()
@description('PostgreSQL administrator password (also written into Key Vault).')
param postgresAdminPassword string

@secure()
@description('Django SECRET_KEY for the backend.')
param djangoSecretKey string

@secure()
@description('JWT signing key (HS256) for backend → frontend tokens.')
param jwtSigningKey string

@secure()
@description('Shared bearer token for inference → backend status callbacks.')
param inferenceCallbackToken string

@description('Maximum replica count for the inference worker (cost ceiling).')
@minValue(1)
@maxValue(20)
param inferenceMaxReplicas int = environment == 'prod' ? 5 : 2

resource rg 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: 'rg-${baseName}-${environment}'
  location: location
}

module observability 'modules/observability.bicep' = {
  scope: rg
  name: 'observability'
  params: {
    baseName: baseName
    environment: environment
    location: location
    retentionDays: 90
  }
}

module storage 'modules/storage.bicep' = {
  scope: rg
  name: 'storage'
  params: {
    storageAccountName: toLower('st${baseName}${environment}')
    location: location
  }
}

module keyvault 'modules/keyvault.bicep' = {
  scope: rg
  name: 'keyvault'
  params: {
    keyVaultName: 'kv-${baseName}-${environment}'
    location: location
    secrets: {
      'django-secret-key': djangoSecretKey
      'jwt-signing-key': jwtSigningKey
      'postgres-password': postgresAdminPassword
      'inference-callback-token': inferenceCallbackToken
    }
  }
}

module servicebus 'modules/servicebus.bicep' = {
  scope: rg
  name: 'servicebus'
  params: {
    namespaceName: 'sb-${baseName}-${environment}'
    queueName: 'tts-jobs'
    location: location
  }
}

module postgres 'modules/postgres.bicep' = {
  scope: rg
  name: 'postgres'
  params: {
    serverName: 'pg-${baseName}-${environment}'
    location: location
    adminLogin: postgresAdminLogin
    adminPassword: postgresAdminPassword
    skuName: environment == 'prod' ? 'Standard_D2ds_v4' : 'Standard_B1ms'
    skuTier: environment == 'prod' ? 'GeneralPurpose' : 'Burstable'
    backupRetentionDays: 7
  }
}

module acr 'modules/acr.bicep' = {
  scope: rg
  name: 'acr'
  params: {
    registryName: toLower('acr${baseName}${environment}')
    location: location
  }
}

module env 'modules/aca-environment.bicep' = {
  scope: rg
  name: 'aca-env'
  params: {
    environmentName: 'cae-${baseName}-${environment}'
    location: location
    logAnalyticsCustomerId: observability.outputs.logAnalyticsCustomerId
    logAnalyticsSharedKey: observability.outputs.logAnalyticsSharedKey
  }
}

module backendApp 'modules/aca-app.bicep' = {
  scope: rg
  name: 'aca-backend'
  params: {
    appName: 'backend-${baseName}-${environment}'
    location: location
    environmentId: env.outputs.environmentId
    image: '${acr.outputs.loginServer}/backend:${backendImageTag}'
    cpu: '1.0'
    memory: '2.0Gi'
    minReplicas: environment == 'prod' ? 1 : 0
    maxReplicas: 10
    targetPort: 8000
    external: false
    scaleType: 'http'
    httpConcurrentRequests: 50
    keyVaultName: keyvault.outputs.keyVaultName
    envVars: [
      { name: 'APP_ENV', value: environment }
      { name: 'POSTGRES_HOST', value: postgres.outputs.fqdn }
      { name: 'POSTGRES_DB', value: 'qwen3' }
      { name: 'POSTGRES_USER', value: postgresAdminLogin }
      { name: 'AZURE_SERVICEBUS_QUEUE', value: 'tts-jobs' }
      { name: 'AZURE_BLOB_CONTAINER_PROFILES', value: 'profiles' }
      { name: 'AZURE_BLOB_CONTAINER_OUTPUTS', value: 'outputs' }
      { name: 'AZURE_BLOB_CONTAINER_TMP', value: 'tmp' }
    ]
    secretRefs: [
      { name: 'DJANGO_SECRET_KEY', secretName: 'django-secret-key' }
      { name: 'JWT_SIGNING_KEY', secretName: 'jwt-signing-key' }
      { name: 'POSTGRES_PASSWORD', secretName: 'postgres-password' }
      { name: 'INFERENCE_CALLBACK_TOKEN', secretName: 'inference-callback-token' }
    ]
  }
}

module inferenceApp 'modules/aca-app.bicep' = {
  scope: rg
  name: 'aca-inference'
  params: {
    appName: 'inference-${baseName}-${environment}'
    location: location
    environmentId: env.outputs.environmentId
    image: '${acr.outputs.loginServer}/inference:${inferenceImageTag}'
    cpu: '4.0'
    memory: '16.0Gi'
    workloadProfileName: 'Consumption-GPU'
    minReplicas: 0
    maxReplicas: inferenceMaxReplicas
    targetPort: 8080
    external: false
    scaleType: 'servicebus'
    serviceBusQueueName: 'tts-jobs'
    serviceBusNamespace: servicebus.outputs.namespaceName
    keyVaultName: keyvault.outputs.keyVaultName
    envVars: [
      { name: 'APP_ENV', value: environment }
      { name: 'AZURE_SERVICEBUS_QUEUE', value: 'tts-jobs' }
    ]
    secretRefs: [
      { name: 'INFERENCE_CALLBACK_TOKEN', secretName: 'inference-callback-token' }
    ]
  }
}

module frontendApp 'modules/aca-app.bicep' = {
  scope: rg
  name: 'aca-frontend'
  params: {
    appName: 'frontend-${baseName}-${environment}'
    location: location
    environmentId: env.outputs.environmentId
    image: '${acr.outputs.loginServer}/frontend:${frontendImageTag}'
    cpu: '0.5'
    memory: '1.0Gi'
    minReplicas: environment == 'prod' ? 1 : 0
    maxReplicas: 5
    targetPort: 8080
    external: false
    scaleType: 'http'
    httpConcurrentRequests: 100
    keyVaultName: keyvault.outputs.keyVaultName
    envVars: [
      { name: 'APP_ENV', value: environment }
      { name: 'VITE_API_BASE_URL', value: '/api' }
    ]
  }
}

module frontdoor 'modules/frontdoor.bicep' = {
  scope: rg
  name: 'frontdoor'
  params: {
    profileName: 'fd-${baseName}-${environment}'
    backendOrigin: backendApp.outputs.fqdn
    frontendOrigin: frontendApp.outputs.fqdn
  }
}

output backendUrl string = backendApp.outputs.fqdn
output frontendUrl string = frontendApp.outputs.fqdn
output inferenceUrl string = inferenceApp.outputs.fqdn
output frontDoorEndpoint string = frontdoor.outputs.endpointHostName
