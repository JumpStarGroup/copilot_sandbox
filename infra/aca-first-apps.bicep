targetScope = 'resourceGroup'

param backendImage string
param webImage string
param sourceHash string
param settings object
param location string = 'southeastasia'
param environmentName string = 'cae-sandbox-sea'
param registryName string = 'acrsandbox286c0155'
param mysqlHost string = ''
param keepaliveEnabled bool = false

@secure()
@minLength(1)
param appDatabaseUrl string
@secure()
@minLength(32)
param appSecret string
@secure()
@minLength(32)
param jwtSecret string
@secure()
@minLength(1)
param githubClientSecret string

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' existing = {
  name: environmentName
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}
resource identities 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = [for role in ['api', 'worker', 'web', 'keepalive']: {
  name: 'id-sandbox-${role}'
}]

var tags = {
  project: 'copilot-sandbox'
  task: 'aca-cloud-deployment'
  environment: 'poc'
  sourceHash: sourceHash
}
var azureEnv = [
  { name: 'AZURE_AUTH_MODE', value: 'managed_identity' }
  { name: 'AZURE_SUBSCRIPTION_ID', value: settings.sandboxSubscriptionId }
  { name: 'AZURE_RESOURCE_GROUP', value: settings.sandboxResourceGroup }
  { name: 'AZURE_SANDBOX_GROUP', value: settings.sandboxGroup }
  { name: 'AZURE_REGION', value: settings.sandboxRegion }
  { name: 'AZURE_SANDBOX_API_VERSION', value: '2026-09-01-preview' }
]
var databaseEnv = [
  { name: 'DATABASE_URL', secretRef: 'app-database-url' }
  { name: 'DATABASE_TLS_REQUIRED', value: 'true' }
]
var targetDatabaseEnv = empty(mysqlHost) ? [] : [{ name: 'MYSQL_HOST', value: mysqlHost }]
var publicBaseUrl = 'https://ca-sandbox-web.${environment.properties.defaultDomain}'
var backgroundProbes = [for kind in ['Startup', 'Readiness']: {
  type: kind
  httpGet: { path: '/readyz', port: 8081, scheme: 'HTTP' }
  periodSeconds: 10
  timeoutSeconds: 5
  failureThreshold: 30
}]

resource api 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'ca-sandbox-api'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identities[0].id}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 5000, transport: 'http', allowInsecure: false }
      registries: [{ server: registry.properties.loginServer, identity: identities[0].id }]
      secrets: [
        { name: 'app-database-url', value: appDatabaseUrl }
        { name: 'app-secret', value: appSecret }
        { name: 'jwt-secret', value: jwtSecret }
        { name: 'github-client-secret', value: githubClientSecret }
      ]
    }
    template: {
      containers: [{
        name: 'api'
        image: backendImage
        command: ['python', '-m', 'backend.cloud_first']
        args: ['api']
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: concat(databaseEnv, targetDatabaseEnv, azureEnv, [
          { name: 'APP_SECRET', secretRef: 'app-secret' }
          { name: 'JWT_SECRET', secretRef: 'jwt-secret' }
          { name: 'GITHUB_CLIENT_SECRET', secretRef: 'github-client-secret' }
          { name: 'GITHUB_CLIENT_ID', value: settings.githubClientId }
          { name: 'ADMIN_GITHUB_LOGINS', value: settings.adminGithubLogins }
          { name: 'PUBLIC_BASE_URL', value: publicBaseUrl }
          { name: 'COOKIE_SECURE', value: 'true' }
          { name: 'APPROVAL_ONLY', value: 'false' }
          { name: 'CONDITIONAL_KEEPALIVE_ENABLED', value: string(keepaliveEnabled) }
          { name: 'PAT_ACTIVATION_AVAILABLE', value: 'true' }
          { name: 'AZURE_MANAGED_IDENTITY_CLIENT_ID', value: identities[0].properties.clientId }
        ])
        probes: [for kind in ['Startup', 'Readiness']: {
          type: kind
          httpGet: { path: '/api/health', port: 5000, scheme: 'HTTP' }
          periodSeconds: 10
          timeoutSeconds: 5
          failureThreshold: 30
        }]
      }]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

resource worker 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'ca-sandbox-worker'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identities[1].id}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [{ server: registry.properties.loginServer, identity: identities[1].id }]
      secrets: [{ name: 'app-database-url', value: appDatabaseUrl }]
    }
    template: {
      containers: [{
        name: 'worker'
        image: backendImage
        command: ['python', '-m', 'backend.cloud_first']
        args: ['worker']
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: concat(databaseEnv, targetDatabaseEnv, azureEnv, [
          { name: 'AZURE_MANAGED_IDENTITY_CLIENT_ID', value: identities[1].properties.clientId }
          { name: 'AZURE_SANDBOX_DISK_IMAGE', value: settings.sandboxDiskImage }
          { name: 'AZURE_SANDBOX_DISK_IMAGE_PUBLIC', value: string(settings.sandboxDiskImagePublic) }
          { name: 'AZURE_SANDBOX_CPU', value: settings.sandboxCpu }
          { name: 'AZURE_SANDBOX_MEMORY', value: settings.sandboxMemory }
          { name: 'AZURE_SANDBOX_IDLE_SECONDS', value: string(settings.sandboxIdleSeconds) }
          { name: 'CONDITIONAL_KEEPALIVE_ENABLED', value: string(keepaliveEnabled) }
          { name: 'ACA_BACKGROUND_READINESS', value: 'true' }
        ])
        probes: backgroundProbes
      }]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

resource keepalive 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'ca-sandbox-keepalive'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identities[3].id}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [{ server: registry.properties.loginServer, identity: identities[3].id }]
      secrets: [{ name: 'app-database-url', value: appDatabaseUrl }]
    }
    template: {
      containers: [{
        name: 'keepalive'
        image: backendImage
        command: ['python', '-m', 'backend.keepalive']
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: concat(databaseEnv, azureEnv, [
          { name: 'AZURE_MANAGED_IDENTITY_CLIENT_ID', value: identities[3].properties.clientId }
          { name: 'CONDITIONAL_KEEPALIVE_ENABLED', value: string(keepaliveEnabled) }
          { name: 'ACA_BACKGROUND_READINESS', value: 'true' }
        ])
        probes: backgroundProbes
      }]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

resource web 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'ca-sandbox-web'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identities[2].id}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8080, transport: 'http', allowInsecure: false }
      registries: [{ server: registry.properties.loginServer, identity: identities[2].id }]
    }
    template: {
      containers: [{
        name: 'web'
        image: webImage
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
        env: [{ name: 'API_HOST', value: api.properties.configuration.ingress.fqdn }]
        probes: [for kind in ['Startup', 'Readiness']: {
          type: kind
          httpGet: { path: '/healthz', port: 8080, scheme: 'HTTP' }
          periodSeconds: 10
          timeoutSeconds: 5
          failureThreshold: 30
        }]
      }]
      scale: { minReplicas: 0, maxReplicas: 3 }
    }
  }
}

output publicBaseUrl string = publicBaseUrl
