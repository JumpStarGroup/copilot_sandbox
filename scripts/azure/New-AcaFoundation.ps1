[CmdletBinding()]
param(
    [ValidatePattern('^[a-z][a-z0-9]{2,11}$')]
    [string]$Prefix = 'sandbox',
    [switch]$Create
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:AZURE_CORE_COLLECT_TELEMETRY = 'false'
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'
$subscription = '66891254-8e6d-4508-8f5d-ff450c6f7194'
$location = 'southeastasia'
$group = "rg-$Prefix-sea"
$hash = [System.Security.Cryptography.SHA256]::Create()
try {
    $bytes = $hash.ComputeHash([System.Text.Encoding]::UTF8.GetBytes("$subscription/$group"))
    $suffix = ([System.BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant().Substring(0, 8)
}
finally {
    $hash.Dispose()
}
$registry = "acr$Prefix$suffix"
$vault = "kv-$Prefix-$suffix"
$workspace = "log-$Prefix-sea"
$vnet = "vnet-$Prefix-sea"
$environment = "cae-$Prefix-sea"
$tags = @('project=copilot-sandbox', 'environment=poc', 'task=aca-cloud-deployment')

function Invoke-Az {
    param([string[]]$Arguments)
    $lines = & az @Arguments --subscription $subscription --only-show-errors --output json
    if ($LASTEXITCODE -ne 0) {
        throw "Azure command failed: $($Arguments[0]). Stop; do not delete or blindly retry partial resources."
    }
    $json = $lines -join "`n"
    if (-not [string]::IsNullOrWhiteSpace($json)) {
        return ($json | ConvertFrom-Json)
    }
}

Write-Host "Target: $subscription / $location"
Write-Host "Resources: $group, $registry, $workspace, $vault, $vnet, $environment"
Write-Host 'Network: 10.42.0.0/16; ACA 10.42.0.0/23; reserved MySQL 10.42.2.0/24.'
Write-Host 'Costs may include ACR Basic, log ingestion and ACA managed networking.'

$account = Invoke-Az @('account', 'show', '--query', '{id:id,state:state,cloud:environmentName}')
if ($account.id -ne $subscription -or $account.state -ne 'Enabled' -or $account.cloud -ne 'AzureCloud') {
    throw 'The approved subscription must be Enabled in AzureCloud. No context will be changed.'
}
$region = Invoke-Az @(
    'rest', '--method', 'get', '--url',
    "https://management.azure.com/subscriptions/$subscription/locations?api-version=2022-12-01",
    '--query', "value[?name=='southeastasia'].name"
)
if (@($region).Count -ne 1 -or @($region)[0] -ne $location) {
    throw 'The approved region could not be verified.'
}
$exists = Invoke-Az @('group', 'exists', '--name', $group)
if ($exists -isnot [bool]) {
    throw 'Resource group existence response is invalid.'
}
if ($exists) {
    throw "Resource group $group already exists. Stop for ownership and partial-run review; nothing will be overwritten."
}

$providers = @(
    'Microsoft.App', 'Microsoft.Network', 'Microsoft.ContainerRegistry',
    'Microsoft.OperationalInsights', 'Microsoft.KeyVault', 'Microsoft.Insights'
)
$missing = @()
foreach ($provider in $providers) {
    $state = Invoke-Az @('provider', 'show', '--namespace', $provider, '--query', 'registrationState')
    Write-Host "$provider : $state"
    if ($state -ne 'Registered') {
        $missing += $provider
    }
}
$acrAvailable = Invoke-Az @('acr', 'check-name', '--name', $registry)
$kvAvailable = Invoke-Az @('keyvault', 'check-name', '--name', $vault)
if (-not $acrAvailable.nameAvailable -or -not $kvAvailable.nameAvailable) {
    throw 'An ACR or Key Vault name is unavailable. Choose another Prefix; do not reuse an existing resource.'
}
if (-not $Create) {
    Write-Host 'Read-only checks completed. This does NOT prove write permissions, policy, quota or application readiness.'
    Write-Host 'No resources were created. Add -Create only to create this approved first batch.'
    return
}

Write-Host 'Creating the approved first batch. MySQL, apps, identities, secrets and role assignments are excluded.'
foreach ($provider in $missing) {
    Write-Host "Registering $provider ..."
    $null = Invoke-Az @('provider', 'register', '--namespace', $provider, '--wait')
    $state = Invoke-Az @('provider', 'show', '--namespace', $provider, '--query', 'registrationState')
    if ($state -ne 'Registered') {
        throw "Provider $provider is not Registered."
    }
}
Write-Host "Creating $group ..."
$null = Invoke-Az (@('group', 'create', '--name', $group, '--location', $location, '--tags') + $tags)
$null = Invoke-Az (@(
    'acr', 'create', '--name', $registry, '--resource-group', $group, '--location', $location,
    '--sku', 'Basic', '--admin-enabled', 'false', '--tags'
) + $tags)
$logs = Invoke-Az (@(
    'monitor', 'log-analytics', 'workspace', 'create', '--workspace-name', $workspace,
    '--resource-group', $group, '--location', $location, '--sku', 'PerGB2018',
    '--retention-time', '30', '--tags'
) + $tags)
$null = Invoke-Az (@(
    'keyvault', 'create', '--name', $vault, '--resource-group', $group, '--location', $location,
    '--sku', 'standard', '--enable-rbac-authorization', 'true', '--no-self-perms',
    '--retention-days', '90', '--tags'
) + $tags)
$null = Invoke-Az (@(
    'network', 'vnet', 'create', '--name', $vnet, '--resource-group', $group,
    '--location', $location, '--address-prefixes', '10.42.0.0/16',
    '--subnet-name', 'aca', '--subnet-prefixes', '10.42.0.0/23', '--tags'
) + $tags)
$acaSubnet = Invoke-Az @(
    'network', 'vnet', 'subnet', 'update', '--name', 'aca', '--vnet-name', $vnet,
    '--resource-group', $group, '--delegations', 'Microsoft.App/environments'
)
$null = Invoke-Az @(
    'network', 'vnet', 'subnet', 'create', '--name', 'mysql', '--vnet-name', $vnet,
    '--resource-group', $group, '--address-prefixes', '10.42.2.0/24'
)
Write-Host "Creating $environment (this can take several minutes) ..."
$envResource = Invoke-Az (@(
    'containerapp', 'env', 'create', '--name', $environment, '--resource-group', $group,
    '--location', $location, '--enable-workload-profiles', 'true', '--internal-only', 'false',
    '--infrastructure-subnet-resource-id', $acaSubnet.id, '--logs-destination', 'azure-monitor', '--tags'
) + $tags)
# Azure Monitor routing avoids reading or passing Log Analytics shared keys.
$null = Invoke-Az @(
    'monitor', 'diagnostic-settings', 'create', '--name', 'aca-to-log-analytics',
    '--resource', $envResource.id, '--workspace', $logs.id,
    '--logs', "@$(Join-Path $PSScriptRoot 'foundation.logs.json')"
)
$result = Invoke-Az @(
    'containerapp', 'env', 'show', '--name', $environment, '--resource-group', $group,
    '--query', '{id:id,state:properties.provisioningState,domain:properties.defaultDomain,internal:properties.vnetConfiguration.internal,logs:properties.appLogsConfiguration.destination,profiles:properties.workloadProfiles}'
)
if ($result.state -ne 'Succeeded' -or $result.internal -ne $false -or $result.logs -ne 'azure-monitor') {
    throw 'ACA environment did not reach the expected state/configuration. Keep partial resources for review.'
}
$profiles = @($result.profiles)
if ($profiles.Count -ne 1 -or $profiles[0].workloadProfileType -ne 'Consumption') {
    throw 'Expected only the Consumption workload profile; review the actual environment.'
}
$diag = Invoke-Az @(
    'monitor', 'diagnostic-settings', 'show', '--name', 'aca-to-log-analytics', '--resource', $result.id
)
if ($diag.workspaceId -ne $logs.id) {
    throw 'Diagnostic settings do not point to the created Log Analytics workspace.'
}
Write-Host 'First batch created and ACA/diagnostic configuration read back. No website has been deployed.'
$result | Select-Object id, state, domain, internal, logs | Format-List
Write-Host "Resource group: $group"
Write-Host "ACR: $registry"
Write-Host "Key Vault: $vault (empty, RBAC enabled; no new role assignments)"
Write-Host 'MySQL subnet is reserved but not delegated. Review purge protection before storing real secrets.'
