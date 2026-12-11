targetScope = 'resourceGroup'

param backendImage string
param webDigest string
param sourceHash string
param location string = 'southeastasia'
param environmentName string = 'cae-sandbox-sea'
param registryName string = 'acrsandbox286c0155'
param mysqlHost string = ''

var databaseEnv = [
  { name: 'DATABASE_URL', secretRef: 'migration-database-url' }
  { name: 'DATABASE_TLS_REQUIRED', value: 'true' }
]
var targetDatabaseEnv = empty(mysqlHost) ? [] : [{ name: 'MYSQL_HOST', value: mysqlHost }]

@secure()
@minLength(1)
param migrationDatabaseUrl string

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' existing = {
  name: environmentName
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'id-sandbox-migration'
}

resource migration 'Microsoft.App/jobs@2025-01-01' = {
  name: 'job-sandbox-first-migration'
  location: location
  tags: {
    project: 'copilot-sandbox'
    task: 'aca-cloud-deployment'
    environment: 'poc'
    sourceHash: sourceHash
    webDigest: webDigest
    migrationRevision: '0009_keepalive_rules'
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identity.id}': {}
    }
  }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaRetryLimit: 0
      replicaTimeout: 600
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
      secrets: [{ name: 'migration-database-url', value: migrationDatabaseUrl }]
    }
    template: {
      containers: [{
        name: 'migration'
        image: backendImage
        command: ['python', '-m', 'backend.cloud_first']
        args: ['migrate']
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
        env: concat(databaseEnv, targetDatabaseEnv)
      }]
    }
  }
}
