targetScope = 'resourceGroup'

param location string = 'southeastasia'
param serverName string
param vnetName string = 'vnet-sandbox-sea'
param privateDnsZoneName string = 'sandbox.mysql.database.azure.com'
param administratorLogin string = 'sandboxadmin'

@secure()
@minLength(16)
@maxLength(128)
@description('Enter only at the Azure CLI secure prompt. Never put the password in argv or a parameter file.')
param administratorLoginPassword string

var tags = {
  project: 'copilot-sandbox'
  environment: 'poc'
  task: 'aca-cloud-deployment'
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' existing = {
  name: vnetName
}

resource mysqlSubnet 'Microsoft.Network/virtualNetworks/subnets@2024-05-01' existing = {
  parent: vnet
  name: 'mysql'
}

resource dns 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: privateDnsZoneName
  location: 'global'
  tags: tags
}

resource dnsLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: dns
  name: 'mysql-vnet-link'
  location: 'global'
  properties: {
    registrationEnabled: false
    virtualNetwork: {
      id: vnet.id
    }
  }
}

resource mysql 'Microsoft.DBforMySQL/flexibleServers@2024-12-30' = {
  name: serverName
  location: location
  tags: tags
  sku: {
    name: 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    createMode: 'Default'
    version: '8.4'
    administratorLogin: administratorLogin
    administratorLoginPassword: administratorLoginPassword
    storage: {
      storageSizeGB: 20
      autoGrow: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    dataEncryption: {
      type: 'SystemManaged'
    }
    network: {
      publicNetworkAccess: 'Disabled'
      delegatedSubnetResourceId: mysqlSubnet.id
      privateDnsZoneResourceId: dns.id
    }
  }
  dependsOn: [
    dnsLink
  ]
}

resource secureTransport 'Microsoft.DBforMySQL/flexibleServers/configurations@2024-12-30' = {
  parent: mysql
  name: 'require_secure_transport'
  properties: {
    source: 'user-override'
    value: 'ON'
  }
}

resource database 'Microsoft.DBforMySQL/flexibleServers/databases@2024-12-30' = {
  parent: mysql
  name: 'sandbox'
  properties: {
    charset: 'utf8mb4'
    collation: 'utf8mb4_0900_ai_ci'
  }
}

output serverResourceId string = mysql.id
output serverFqdn string = mysql.properties.fullyQualifiedDomainName
output privateDnsZoneId string = dns.id
output databaseName string = database.name
