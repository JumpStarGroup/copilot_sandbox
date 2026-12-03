[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$TargetFile,
    [ValidateSet('Plan', 'Infra', 'PrepareBootstrap', 'Bootstrap', 'PrepareMigration', 'Migrate', 'Deploy', 'Verify')]
    [string]$Phase = 'Plan',
    [string]$SettingsFile,
    [switch]$ConfirmSecretsReady
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:AZURE_CORE_COLLECT_TELEMETRY = 'false'
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'
. (Join-Path $PSScriptRoot 'AcaFirstTarget.ps1')
$target = Read-AcaFirstTarget $TargetFile
if (($Phase -eq 'Deploy') -ne [bool]$SettingsFile) { throw 'Specify -SettingsFile only and always for Deploy.' }
if (($Phase -in @('Bootstrap', 'Migrate')) -ne [bool]$ConfirmSecretsReady) {
    throw 'Specify -ConfirmSecretsReady for Bootstrap or Migrate only, after reviewing the correct Job secrets.'
}

function Read-TargetAzure {
    param([string[]]$Arguments)
    $result = & az @Arguments --subscription $target.Subscription --only-show-errors --output json
    if ($LASTEXITCODE -ne 0) { throw "Azure check failed: $($Arguments[0]); no automatic retry." }
    return (($result -join "`n") | ConvertFrom-Json)
}

function Read-Foundation {
    $deployment = Read-TargetAzure @('deployment', 'group', 'show', '--name', 'sandbox-first-infra',
        '--resource-group', $target.Group, '--query', '{state:properties.provisioningState,mysqlHost:properties.outputs.mysqlHost.value,webUrl:properties.outputs.webUrl.value}')
    if ($deployment.state -ne 'Succeeded' -or $deployment.mysqlHost -cne "$($target.Server).mysql.database.azure.com" -or
        $deployment.webUrl -notmatch '^https://ca-sandbox-web\.[a-z0-9.-]+\.azurecontainerapps\.io$') {
        throw 'Infrastructure deployment or outputs could not be verified. No initialization was started.'
    }
    return $deployment
}

Write-Host "Target: $($target.Subscription) / $($target.Group) / $($target.Location) / $Phase"
Write-Host "ACR: $($target.Registry); ACA: $($target.Environment); MySQL host: $($target.Server).mysql.database.azure.com"
$account = Read-TargetAzure @('account', 'show', '--query', '{id:id,state:state,cloud:environmentName}')
if ($account.id -ne $target.Subscription -or $account.state -ne 'Enabled' -or $account.cloud -ne 'AzureCloud') {
    throw 'The target subscription must be Enabled in AzureCloud. The active context will not be changed.'
}

if ($Phase -in @('Plan', 'Infra')) {
    $region = @(Read-TargetAzure @('rest', '--method', 'get', '--url',
        "https://management.azure.com/subscriptions/$($target.Subscription)/locations?api-version=2022-12-01",
        '--query', "value[?name=='$($target.Location)'].name"))
    if ($region.Count -ne 1 -or $region[0] -ne $target.Location) { throw 'Target Azure region is not available in this subscription.' }
    $exists = Read-TargetAzure @('group', 'exists', '--name', $target.Group)
    if ($exists -isnot [bool]) { throw 'Resource group existence response was not a boolean.' }
    if ($exists) {
        if ($Phase -eq 'Infra') { throw 'Target group already exists. Infra will not adopt or overwrite it; inspect the actual state.' }
        Write-Host 'Target group exists. Inventory only; do not rerun Infra.'
        Read-TargetAzure @('resource', 'list', '--resource-group', $target.Group, '--query', '[].{name:name,type:type}') |
            Format-Table -AutoSize
        return
    }

    $missing = @(foreach ($provider in @('Microsoft.App', 'Microsoft.ContainerRegistry', 'Microsoft.DBforMySQL',
        'Microsoft.Insights', 'Microsoft.ManagedIdentity', 'Microsoft.Network', 'Microsoft.OperationalInsights')) {
        if ((Read-TargetAzure @('provider', 'show', '--namespace', $provider, '--query', 'registrationState')) -ne 'Registered') {
            $provider
        }
    })
    if ($missing.Count) { throw "Register required providers through an authorized operator: $($missing -join ', ')." }
    $acr = Read-TargetAzure @('acr', 'check-name', '--name', $target.Registry)
    if ($acr.nameAvailable -ne $true) { throw 'Target registry name is unavailable; choose a different prefix.' }
    $skus = @(Read-TargetAzure @(
        'mysql', 'flexible-server', 'list-skus', '--location', $target.Location,
        '--query', "[].supportedFlexibleServerEditions[] | [?name=='Burstable'].supportedServerVersions[] | [?name=='8.4'].supportedSkus[] | [?name=='Standard_B1ms'].name"
    ))
    if ('Standard_B1ms' -notin $skus) { throw 'The selected region does not list MySQL 8.4 Burstable Standard_B1ms; no substitute will be chosen.' }
    if ($Phase -eq 'Plan') {
        Write-Host 'Preflight passed. No writes. Infra creates an isolated VNet, ACR, ACA environment and private MySQL; policy and quota are not proven.'
        return
    }
    $template = Join-Path $PSScriptRoot '..\..\infra\aca-new-foundation.bicep'
    & az bicep build --file $template --stdout --only-show-errors | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Foundation Bicep compilation failed; no resources were created.' }
    Write-Host 'Infra creates a new dedicated resource group before ARM what-if. Declining what-if leaves the group. Resources may incur costs.'
    $created = Read-TargetAzure @('group', 'create', '--name', $target.Group, '--location', $target.Location,
        '--tags', 'project=copilot-sandbox', 'task=aca-cloud-deployment', 'environment=poc',
        '--query', '{id:id,location:location}')
    if ($created.id -ne "/subscriptions/$($target.Subscription)/resourceGroups/$($target.Group)" -or
        $created.location -ne $target.Location) { throw 'Resource group creation could not be verified; do not rerun.' }
    Write-Host 'Enter the new administrator password only at the secure CLI prompt; repeat the same value if prompted again.'
    $arguments = @('deployment', 'group', 'create', '--name', 'sandbox-first-infra', '--resource-group', $target.Group,
        '--template-file', $template, '--parameters', "location=$($target.Location)", "environmentName=$($target.Environment)",
        "registryName=$($target.Registry)", "workspaceName=$($target.Workspace)", "vnetName=$($target.Vnet)",
        "serverName=$($target.Server)", "privateDnsZoneName=$($target.Zone)", '--mode', 'Incremental',
        '--confirm-with-what-if', '--what-if-result-format', 'ResourceIdOnly', '--validation-level', 'Provider')
    & az @arguments --subscription $target.Subscription --only-show-errors --output none
    if ($LASTEXITCODE -ne 0) { throw 'Infrastructure deployment failed or was declined. Keep partial state for review; do not rerun Infra.' }
    $deployment = Read-Foundation
    Write-Host "Infrastructure deployed. OAuth callback: $($deployment.webUrl)/api/auth/callback"
    Write-Host 'Next: PrepareBootstrap. No accounts, tables or applications have been created.'
    return
}

$null = Read-Foundation
$arguments = @{ TargetFile = $TargetFile }
if ($Phase -in @('PrepareBootstrap', 'Bootstrap')) {
    if ($Phase -eq 'PrepareBootstrap') { $arguments.Prepare = $true }
    else { $arguments.Run = $true; $arguments.ConfirmSecretsReady = $true }
    & (Join-Path $PSScriptRoot 'Initialize-AcaMySql.ps1') @arguments
} else {
    switch ($Phase) {
        'PrepareMigration' { $arguments.Prepare = $true }
        'Migrate' { $arguments.Migrate = $true; $arguments.ConfirmSecretsReady = $true }
        'Deploy' { $arguments.Deploy = $true; $arguments.SettingsFile = $SettingsFile }
        'Verify' { $arguments.Verify = $true }
    }
    & (Join-Path $PSScriptRoot 'Deploy-AcaFirst.ps1') @arguments
}
