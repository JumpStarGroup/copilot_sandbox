[CmdletBinding()]
param(
    [switch]$Create,
    [switch]$UseReviewedMysqlNsg
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:AZURE_CORE_COLLECT_TELEMETRY = 'false'
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'
$subscription = '66891254-8e6d-4508-8f5d-ff450c6f7194'
$group = 'rg-sandbox-sea'
$location = 'southeastasia'
$server = 'mysql-sandbox-286c0155'
$vnet = 'vnet-sandbox-sea'
$zone = 'sandbox.mysql.database.azure.com'
$deployment = 'mysql-sandbox-first'
$template = Join-Path $PSScriptRoot '..\..\infra\aca-mysql.bicep'
$groupId = "/subscriptions/$subscription/resourceGroups/$group"
$vnetId = "$groupId/providers/Microsoft.Network/virtualNetworks/$vnet"
$subnetId = "$vnetId/subnets/mysql"
$reviewedNsgId = "$groupId/providers/Microsoft.Network/networkSecurityGroups/vnet-sandbox-sea-mysql-nsg-southeastasia"
$serverId = "$groupId/providers/Microsoft.DBforMySQL/flexibleServers/$server"
$zoneId = "$groupId/providers/Microsoft.Network/privateDnsZones/$zone"
$mysqlApi = '2024-12-30'

function Invoke-Az {
    param([string[]]$Arguments)
    $lines = & az @Arguments --subscription $subscription --only-show-errors --output json
    if ($LASTEXITCODE -ne 0) {
        throw "Azure command failed: $($Arguments[0]). Stop for review; do not blindly retry or delete resources."
    }
    $json = $lines -join "`n"
    if (-not [string]::IsNullOrWhiteSpace($json)) {
        return ($json | ConvertFrom-Json)
    }
}

Write-Host "Target: $subscription / $group / $location"
Write-Host "MySQL: $server, version 8.4, B1ms, storage 20 GiB, auto-grow off, no HA, local backup 7 days."
Write-Host 'This creates no application, business accounts, secrets, identities or role assignments.'
$account = Invoke-Az @('account', 'show', '--query', '{id:id,state:state,cloud:environmentName}')
if ($account.id -ne $subscription -or $account.state -ne 'Enabled' -or $account.cloud -ne 'AzureCloud') {
    throw 'The approved subscription could not be verified; no context will be changed.'
}
$rg = Invoke-Az @('group', 'show', '--name', $group, '--query', '{id:id,location:location,tags:tags}')
if ($rg.id -ne $groupId -or $rg.location -ne $location -or
    $rg.tags.project -ne 'copilot-sandbox' -or $rg.tags.task -ne 'aca-cloud-deployment') {
    throw 'The resource group is not the expected first-batch task resource.'
}
$envState = Invoke-Az @(
    'containerapp', 'env', 'show', '--name', 'cae-sandbox-sea', '--resource-group', $group,
    '--query', 'properties.provisioningState'
)
if ($envState -ne 'Succeeded') {
    throw 'The first-batch ACA Environment is not Succeeded.'
}
$existing = @(Invoke-Az @(
    'resource', 'list', '--resource-group', $group,
    '--query', "[?name=='$server' || name=='$zone'].{name:name,type:type}"
))
if ($existing.Count -gt 0) {
    throw 'A target MySQL or DNS resource already exists. Review ownership/partial creation before proceeding.'
}
$subnet = Invoke-Az @(
    'network', 'vnet', 'subnet', 'show', '--name', 'mysql', '--vnet-name', $vnet,
    '--resource-group', $group,
    '--query', '{id:id,prefix:addressPrefix,delegations:delegations[].serviceName,ipConfigurations:ipConfigurations[].id,privateEndpoints:privateEndpoints[].id,nsg:networkSecurityGroup.id,route:routeTable.id,serviceEndpoints:serviceEndpoints[].service,serviceEndpointPolicies:serviceEndpointPolicies[].id}'
)
if ($subnet.id -ne $subnetId -or $subnet.prefix -ne '10.42.2.0/24' -or
    @($subnet.ipConfigurations | Where-Object { $null -ne $_ }).Count -gt 0 -or
    @($subnet.privateEndpoints | Where-Object { $null -ne $_ }).Count -gt 0 -or
    $null -ne $subnet.route -or
    @($subnet.serviceEndpoints | Where-Object { $null -ne $_ }).Count -gt 0 -or
    @($subnet.serviceEndpointPolicies | Where-Object { $null -ne $_ }).Count -gt 0) {
    throw 'The reserved subnet is not the expected empty, unmodified task subnet.'
}
if ($null -ne $subnet.nsg) {
    if (-not $UseReviewedMysqlNsg -or $subnet.nsg -ne $reviewedNsgId) {
        throw 'The subnet has an unapproved NSG. Use -UseReviewedMysqlNsg only for the explicitly reviewed task NSG.'
    }
    $reviewedNsg = Invoke-Az @(
        'network', 'nsg', 'show', '--name', 'vnet-sandbox-sea-mysql-nsg-southeastasia',
        '--resource-group', $group,
        '--query', '{id:id,state:provisioningState,tags:tags,subnets:subnets[].id,rules:securityRules[].name}'
    )
    $linkedSubnets = @($reviewedNsg.subnets)
    if ($reviewedNsg.id -ne $reviewedNsgId -or $reviewedNsg.state -ne 'Succeeded' -or
        $null -eq $reviewedNsg.tags -or
        $reviewedNsg.tags.project -ne 'copilot-sandbox' -or
        $reviewedNsg.tags.task -ne 'aca-cloud-deployment' -or $reviewedNsg.tags.environment -ne 'poc' -or
        $linkedSubnets.Count -ne 1 -or $linkedSubnets[0] -ne $subnetId -or
        @($reviewedNsg.rules | Where-Object { $null -ne $_ }).Count -gt 0) {
        throw 'The reviewed NSG configuration changed; stop for a fresh review. No NSG will be modified.'
    }
    Write-Host 'Reviewed task NSG verified and retained; no NSG rules or associations will be changed.'
}
elseif ($UseReviewedMysqlNsg) {
    throw 'The reviewed NSG is no longer associated with the subnet; stop for a fresh review.'
}
$otherDelegations = @($subnet.delegations | Where-Object { $_ -and $_ -ne 'Microsoft.DBforMySQL/flexibleServers' })
if ($otherDelegations.Count -gt 0) {
    throw 'The subnet is delegated to another service; it will not be overwritten.'
}
$sku = @(Invoke-Az @(
    'mysql', 'flexible-server', 'list-skus', '--location', $location,
    '--query', "[].supportedFlexibleServerEditions[] | [?name=='Burstable'].supportedServerVersions[] | [?name=='8.4'].supportedSkus[] | [?name=='Standard_B1ms'].{name:name,vCores:vCores,memoryMb:supportedMemoryPerVCoreMb}"
))
if ($sku.Count -eq 0) {
    throw 'The approved 8.4/Burstable/B1ms SKU is not in regional capability metadata. No substitute will be chosen.'
}
$registration = Invoke-Az @('provider', 'show', '--namespace', 'Microsoft.DBforMySQL', '--query', 'registrationState')
Write-Host "MySQL provider: $registration"
if (-not $Create) {
    Write-Host 'Read-only preflight completed. Write permissions, policy, quota and global server-name availability are not proven.'
    Write-Host 'Add -Create only to create the approved second batch. Do not rerun after partial failure without review.'
    return
}

& az bicep version --only-show-errors
if ($LASTEXITCODE -ne 0) {
    throw 'Bicep is missing. Stop; this script will not install or upgrade shared tooling.'
}
& az bicep build --file $template --stdout --only-show-errors | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Local Bicep compilation failed before any mutation.'
}
if ($registration -ne 'Registered') {
    $null = Invoke-Az @('provider', 'register', '--namespace', 'Microsoft.DBforMySQL', '--wait')
    $registration = Invoke-Az @('provider', 'show', '--namespace', 'Microsoft.DBforMySQL', '--query', 'registrationState')
    if ($registration -ne 'Registered') {
        throw 'MySQL provider registration did not complete.'
    }
}
if (@($subnet.delegations | Where-Object { $_ -eq 'Microsoft.DBforMySQL/flexibleServers' }).Count -eq 0) {
    Write-Host 'Delegating only the approved reserved MySQL subnet ...'
    $null = Invoke-Az @(
        'network', 'vnet', 'subnet', 'update', '--name', 'mysql', '--vnet-name', $vnet,
        '--resource-group', $group, '--delegations', 'Microsoft.DBforMySQL/flexibleServers'
    )
}
else {
    Write-Host 'Existing MySQL delegation retained; no subnet update needed.'
}
$delegated = Invoke-Az @(
    'network', 'vnet', 'subnet', 'show', '--name', 'mysql', '--vnet-name', $vnet,
    '--resource-group', $group,
    '--query', '{id:id,delegations:delegations[].serviceName,nsg:networkSecurityGroup.id}'
)
if ($delegated.id -ne $subnetId -or
    @($delegated.delegations).Count -ne 1 -or
    $delegated.delegations[0] -ne 'Microsoft.DBforMySQL/flexibleServers' -or
    $delegated.nsg -ne $subnet.nsg) {
    throw 'MySQL subnet delegation or retained NSG association could not be verified.'
}
Write-Host 'At the Azure CLI secure prompt, enter a strong 16-128 character admin password and save it privately.'
Write-Host 'The CLI may ask again after what-if confirmation. Enter the same full password at every secure prompt; never leave it blank.'
Write-Host 'Review the ARM what-if resource IDs. Accept only this batch DNS/link/MySQL/database/TLS configuration.'
Write-Host 'Declining or failing retains subnet delegation and any partial resources. No automatic cleanup.'
# Azure CLI prompts for the missing secure parameter; never pass the password via argv or a file.
& az deployment group create --subscription $subscription --resource-group $group `
    --name $deployment --template-file $template `
    --parameters "serverName=$server" "vnetName=$vnet" "privateDnsZoneName=$zone" "location=$location" `
    --mode Incremental --validation-level Provider --confirm-with-what-if `
    --what-if-result-format ResourceIdOnly --no-prompt false --only-show-errors `
    --query properties.provisioningState --output tsv
if ($LASTEXITCODE -ne 0) {
    throw 'MySQL deployment failed or was rejected. Keep resources for review; do not blindly rerun.'
}
$deploymentState = Invoke-Az @(
    'deployment', 'group', 'show', '--resource-group', $group, '--name', $deployment,
    '--query', 'properties.provisioningState'
)
if ($deploymentState -ne 'Succeeded') {
    throw 'The deployment is not Succeeded; the second batch is not complete.'
}
$actual = Invoke-Az @(
    'rest', '--method', 'get', '--url', "https://management.azure.com${serverId}?api-version=$mysqlApi",
    '--query', '{name:name,state:properties.state,version:properties.version,sku:sku,storage:properties.storage,network:properties.network,backup:properties.backup,ha:properties.highAvailability,host:properties.fullyQualifiedDomainName}'
)
if ($actual.state -ne 'Ready' -or $actual.version -ne '8.4' -or
    $actual.sku.name -ne 'Standard_B1ms' -or $actual.sku.tier -ne 'Burstable' -or
    $actual.storage.storageSizeGB -ne 20 -or $actual.storage.autoGrow -ne 'Disabled' -or
    $actual.network.publicNetworkAccess -ne 'Disabled' -or
    $actual.network.delegatedSubnetResourceId -ne $subnetId -or
    $actual.network.privateDnsZoneResourceId -ne $zoneId -or
    $actual.backup.backupRetentionDays -ne 7 -or $actual.backup.geoRedundantBackup -ne 'Disabled' -or
    $actual.ha.mode -ne 'Disabled' -or [string]::IsNullOrWhiteSpace($actual.host)) {
    throw 'The actual MySQL state/configuration does not match this approved batch.'
}
$transport = Invoke-Az @(
    'rest', '--method', 'get',
    '--url', "https://management.azure.com${serverId}/configurations/require_secure_transport?api-version=$mysqlApi",
    '--query', 'properties.value'
)
if ($transport -ne 'ON') {
    throw 'MySQL secure transport is not ON.'
}
$database = Invoke-Az @(
    'rest', '--method', 'get',
    '--url', "https://management.azure.com${serverId}/databases/sandbox?api-version=$mysqlApi",
    '--query', '{name:name,charset:properties.charset,collation:properties.collation}'
)
if ($database.name -ne 'sandbox' -or $database.charset -ne 'utf8mb4' -or
    $database.collation -ne 'utf8mb4_0900_ai_ci') {
    throw 'The target sandbox database configuration could not be verified.'
}
Write-Host 'MySQL management-plane creation verified. SQL connectivity, TLS handshake and migrations remain untested.'
$actual | Select-Object name, state, version, host | Format-List
Write-Host 'The database has no application schema yet. Do not put the admin account into DATABASE_URL.'
