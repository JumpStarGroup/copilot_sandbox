targetScope = 'resourceGroup'

param location string
param environmentName string
param registryName string
param workspaceName string
param vnetName string
param serverName string
param privateDnsZoneName string

@secure()
@minLength(16)
@maxLength(128)
param administratorLoginPassword string

var tags = {
  project: 'copilot-sandbox'
  task: 'aca-cloud-deployment'
  environment: 'poc'
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: vnetName
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: ['10.42.0.0/16'] }
    subnets: [
      {
        name: 'aca'
        properties: {
          addressPrefix: '10.42.0.0/23'
          delegations: [{ name: 'aca', properties: { serviceName: 'Microsoft.App/environments' } }]
        }
      }
      {
        name: 'mysql'
        properties: {
          addressPrefix: '10.42.2.0/24'
          delegations: [{ name: 'mysql', properties: { serviceName: 'Microsoft.DBforMySQL/flexibleServers' } }]
        }
      }
    ]
  }
}

resource acaSubnet 'Microsoft.Network/virtualNetworks/subnets@2024-05-01' existing = {
  parent: vnet
  name: 'aca'
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: workspaceName
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: environmentName
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: { destination: 'azure-monitor' }
    vnetConfiguration: { infrastructureSubnetId: acaSubnet.id, internal: false }
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
  }
  dependsOn: [vnet]
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'aca-to-log-analytics'
  scope: environment
  properties: {
    workspaceId: workspace.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
  }
}

module mysql 'aca-mysql.bicep' = {
  name: 'sandbox-first-mysql'
  params: {
    location: location
    serverName: serverName
    vnetName: vnet.name
    privateDnsZoneName: privateDnsZoneName
    administratorLoginPassword: administratorLoginPassword
  }
  dependsOn: [environment]
}

output webUrl string = 'https://ca-sandbox-web.${environment.properties.defaultDomain}'
output mysqlHost string = mysql.outputs.serverFqdn
