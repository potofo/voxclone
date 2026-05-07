using '../main.bicep'

param environment = 'dev'
param location = 'japaneast'
param baseName = 'qwen3'
param postgresAdminLogin = 'qwen3admin'

// All ``@secure()`` params are sourced from environment variables in CI:
//   az deployment sub create ... \
//       --parameters postgresAdminPassword=$POSTGRES_ADMIN_PASSWORD \
//                    djangoSecretKey=$DJANGO_SECRET_KEY \
//                    jwtSigningKey=$JWT_SIGNING_KEY \
//                    inferenceCallbackToken=$INFERENCE_CALLBACK_TOKEN
// They are intentionally NOT defaulted here.
param postgresAdminPassword = readEnvironmentVariable('POSTGRES_ADMIN_PASSWORD')
param djangoSecretKey = readEnvironmentVariable('DJANGO_SECRET_KEY')
param jwtSigningKey = readEnvironmentVariable('JWT_SIGNING_KEY')
param inferenceCallbackToken = readEnvironmentVariable('INFERENCE_CALLBACK_TOKEN')

param backendImageTag = readEnvironmentVariable('BACKEND_IMAGE_TAG', 'latest')
param frontendImageTag = readEnvironmentVariable('FRONTEND_IMAGE_TAG', 'latest')
param inferenceImageTag = readEnvironmentVariable('INFERENCE_IMAGE_TAG', 'latest')

param inferenceMaxReplicas = 1
