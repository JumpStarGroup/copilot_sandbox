targetScope = 'resourceGroup'

param image string
param location string = 'southeastasia'
param environmentName string = 'cae-sandbox-sea'
param registryName string = 'acrsandbox286c0155'
param mysqlHost string = 'mysql-sandbox-286c0155.mysql.database.azure.com'

@secure()
@minLength(16)
@maxLength(128)
@description('Existing MySQL administrator password. Enter only at the Azure CLI secure prompt.')
param mysqlAdminPassword string

@secure()
@minLength(1)
@description('Full mysql+pymysql URL for sandbox_app on the sandbox database. Save privately for later application deployment.')
param appDatabaseUrl string

@secure()
@minLength(1)
@description('Full mysql+pymysql URL for sandbox_migrator on the same sandbox database, with a different password.')
param migrationDatabaseUrl string

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' existing = {
  name: environmentName
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'id-mysql-bootstrap'
}

resource bootstrap 'Microsoft.App/jobs@2025-01-01' = {
  name: 'job-mysql-bootstrap'
  location: location
  tags: {
    project: 'copilot-sandbox'
    environment: 'poc'
    task: 'aca-cloud-deployment'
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
      replicaTimeout: 300
      replicaRetryLimit: 0
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        {
          server: registry.properties.loginServer
          identity: identity.id
        }
      ]
      secrets: [
        {
          name: 'mysql-bootstrap-admin'
          value: mysqlAdminPassword
        }
        {
          name: 'mysql-app-database-url'
          value: appDatabaseUrl
        }
        {
          name: 'mysql-migration-database-url'
          value: migrationDatabaseUrl
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'mysql-bootstrap'
          image: image
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: [
            {
              name: 'MYSQL_HOST'
              value: mysqlHost
            }
            {
              name: 'MYSQL_DATABASE'
              value: 'sandbox'
            }
            {
              name: 'MYSQL_ADMIN_PASSWORD'
              secretRef: 'mysql-bootstrap-admin'
            }
            {
              name: 'DATABASE_URL'
              secretRef: 'mysql-app-database-url'
            }
            {
              name: 'MIGRATION_DATABASE_URL'
              secretRef: 'mysql-migration-database-url'
            }
          ]
        }
      ]
    }
  }
}
