[CmdletBinding()]
param(
    [switch]$Prepare,
    [switch]$Run,
    [switch]$ConfirmSecretsReady,
    [string]$TargetFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:AZURE_CORE_COLLECT_TELEMETRY = 'false'
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'

if ($Prepare -and $Run) {
    throw 'Choose either -Prepare or -Run, never both.'
}
if ($Run -and -not $ConfirmSecretsReady) {
    throw 'Verify the three native ACA Job secrets were entered correctly during -Prepare, then pass -ConfirmSecretsReady. Secret values are not read back.'
}

$subscription = '66891254-8e6d-4508-8f5d-ff450c6f7194'
$group = 'rg-sandbox-sea'
$location = 'southeastasia'
$environment = 'cae-sandbox-sea'
$registry = 'acrsandbox286c0155'
$server = 'mysql-sandbox-286c0155'
if ($TargetFile) {
    . (Join-Path $PSScriptRoot 'AcaFirstTarget.ps1')
    $target = Read-AcaFirstTarget $TargetFile
    $subscription = $target.Subscription
    $group = $target.Group
    $location = $target.Location
    $environment = $target.Environment
    $registry = $target.Registry
    $server = $target.Server
}
$database = 'sandbox'
$identityName = 'id-mysql-bootstrap'
$jobName = 'job-mysql-bootstrap'
$repository = 'mysql-bootstrap'
$acrPullRoleId = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
$groupId = "/subscriptions/$subscription/resourceGroups/$group"
$registryId = "$groupId/providers/Microsoft.ContainerRegistry/registries/$registry"
$environmentId = "$groupId/providers/Microsoft.App/managedEnvironments/$environment"
$mysqlId = "$groupId/providers/Microsoft.DBforMySQL/flexibleServers/$server"
$identityId = "$groupId/providers/Microsoft.ManagedIdentity/userAssignedIdentities/$identityName"
$jobId = "$groupId/providers/Microsoft.App/jobs/$jobName"
$fqdn = "$server.mysql.database.azure.com"
$context = Join-Path $PSScriptRoot '..\..\infra\mysql-bootstrap'
$template = Join-Path $PSScriptRoot '..\..\infra\aca-mysql-bootstrap.bicep'

function Invoke-AzJson {
    param([string[]]$Arguments)
    $output = & az @Arguments --subscription $subscription --only-show-errors --output json
    if ($LASTEXITCODE -ne 0) {
        throw "Azure command failed: $($Arguments[0]). Stop and inspect state before retrying."
    }
    $json = $output -join "`n"
    if ([string]::IsNullOrWhiteSpace($json)) {
        return $null
    }
    return ($json | ConvertFrom-Json)
}

function Invoke-AzNone {
    param([string[]]$Arguments)
    $null = & az @Arguments --subscription $subscription --only-show-errors --output none
    if ($LASTEXITCODE -ne 0) {
        throw "Azure command failed: $($Arguments[0]). Stop and inspect state before retrying."
    }
}

function Ensure-RoleAssignment {
    param(
        [string]$PrincipalId,
        [string]$RoleId,
        [string]$Scope
    )
    $query = "[?principalId=='$PrincipalId' && roleDefinitionId=='/subscriptions/$subscription/providers/Microsoft.Authorization/roleDefinitions/$RoleId' && scope=='$Scope']"
    $assignments = @(Invoke-AzJson @(
        'role', 'assignment', 'list',
        '--assignee-object-id', $PrincipalId,
        '--scope', $Scope,
        '--query', $query
    ))
    if ($assignments.Count -eq 0) {
        Invoke-AzNone @(
            'role', 'assignment', 'create',
            '--assignee-object-id', $PrincipalId,
            '--assignee-principal-type', 'ServicePrincipal',
            '--role', $RoleId,
            '--scope', $Scope
        )
        Start-Sleep -Seconds 5
        $assignments = @(Invoke-AzJson @(
            'role', 'assignment', 'list',
            '--assignee-object-id', $PrincipalId,
            '--scope', $Scope,
            '--query', $query
        ))
    }
    if ($assignments.Count -ne 1) {
        throw "Unexpected role assignment state at scope $Scope."
    }
}

function Get-BootstrapJob {
    Invoke-AzJson @(
        'resource', 'show', '--ids', $jobId, '--api-version', '2025-01-01',
        '--query', '{id:id,state:properties.provisioningState,environmentId:properties.environmentId,image:properties.template.containers[0].image,containerNames:properties.template.containers[].name,trigger:properties.configuration.triggerType,retry:properties.configuration.replicaRetryLimit,timeout:properties.configuration.replicaTimeout,completion:properties.configuration.manualTriggerConfig.replicaCompletionCount,parallelism:properties.configuration.manualTriggerConfig.parallelism,identity:identity.userAssignedIdentities,secrets:properties.configuration.secrets[].{name:name,keyVaultUrl:keyVaultUrl},env:properties.template.containers[0].env[].{name:name,value:value,secretRef:secretRef}}'
    )
}

function Assert-BootstrapJob {
    param($Job)
    if ($Job.id -ne $jobId -or $Job.state -ne 'Succeeded' -or
        $Job.environmentId -ne $environmentId -or $null -eq $Job.containerNames -or
        @($Job.containerNames).Count -ne 1 -or
        $identityId -notin @($Job.identity.PSObject.Properties.Name) -or
        $Job.image -notmatch "^$([regex]::Escape($registryInfo.loginServer))/$repository@sha256:[0-9a-f]{64}$" -or
        $Job.trigger -ne 'Manual' -or $Job.retry -ne 0 -or $Job.timeout -ne 300 -or
        $Job.completion -ne 1 -or $Job.parallelism -ne 1) {
        throw 'Bootstrap Job does not match the reviewed environment, image, identity or execution limits; do not start.'
    }
    $expectedEnv = @{
        'MYSQL_ADMIN_PASSWORD' = 'mysql-bootstrap-admin'
        'DATABASE_URL' = 'mysql-app-database-url'
        'MIGRATION_DATABASE_URL' = 'mysql-migration-database-url'
    }
    if (@($Job.secrets).Count -ne 3 -or @($Job.env).Count -ne 5) {
        throw 'Bootstrap Job is missing the expected native ACA secrets or environment variables.'
    }
    foreach ($entry in $expectedEnv.GetEnumerator()) {
        $secret = @($Job.secrets | Where-Object { $_.name -ceq $entry.Value })
        $variable = @($Job.env | Where-Object { $_.name -ceq $entry.Key })
        if ($secret.Count -ne 1 -or -not [string]::IsNullOrWhiteSpace($secret[0].keyVaultUrl) -or
            $variable.Count -ne 1 -or $variable[0].secretRef -cne $entry.Value -or
            -not [string]::IsNullOrEmpty($variable[0].value)) {
            throw 'Bootstrap Job must use the expected native ACA secretRef, not an external reference or plaintext environment value.'
        }
    }
    $fixedEnv = @{
        'MYSQL_HOST' = $fqdn
        'MYSQL_DATABASE' = $database
    }
    foreach ($entry in $fixedEnv.GetEnumerator()) {
        $variable = @($Job.env | Where-Object { $_.name -ceq $entry.Key })
        if ($variable.Count -ne 1 -or $variable[0].value -cne $entry.Value -or
            -not [string]::IsNullOrEmpty($variable[0].secretRef)) {
            throw 'Bootstrap Job database target does not match the reviewed server.'
        }
    }
}

Write-Host "Target: $subscription / $group / $location"
Write-Host "Database: $server / $database; public access remains disabled; TLS remains required."
Write-Host 'This workflow creates two schema-scoped accounts; it does not run Alembic or deploy the application.'

$account = Invoke-AzJson @('account', 'show', '--query', '{id:id,state:state,cloud:environmentName}')
if ($account.id -ne $subscription -or $account.state -ne 'Enabled' -or $account.cloud -ne 'AzureCloud') {
    throw 'The approved Azure subscription could not be verified; no context will be changed.'
}

$resourceGroup = Invoke-AzJson @('group', 'show', '--name', $group, '--query', '{id:id,location:location,tags:tags}')
if ($resourceGroup.id -ne $groupId -or $resourceGroup.location -ne $location -or
    $resourceGroup.tags.project -ne 'copilot-sandbox' -or $resourceGroup.tags.task -ne 'aca-cloud-deployment') {
    throw 'The resource group does not match the approved task scope.'
}

$environmentState = Invoke-AzJson @(
    'containerapp', 'env', 'show', '--name', $environment, '--resource-group', $group,
    '--query', 'properties.provisioningState'
)
if ($environmentState -ne 'Succeeded') {
    throw 'The expected ACA environment is not Succeeded.'
}

$mysql = Invoke-AzJson @(
    'resource', 'show', '--ids', $mysqlId, '--api-version', '2024-12-30',
    '--query', '{state:properties.state,host:properties.fullyQualifiedDomainName,public:properties.network.publicNetworkAccess}'
)
if ($mysql.state -ne 'Ready' -or $mysql.host -ne $fqdn -or $mysql.public -ne 'Disabled') {
    throw "The expected private MySQL server must be Ready with public access Disabled (current state: $($mysql.state)). If Stopped, have an authorized operator start it and wait for Ready."
}
$tls = Invoke-AzJson @(
    'mysql', 'flexible-server', 'parameter', 'show', '--resource-group', $group,
    '--server-name', $server, '--name', 'require_secure_transport', '--query', 'value'
)
if ("$tls".ToUpperInvariant() -ne 'ON') {
    throw 'MySQL require_secure_transport is not ON.'
}

$registryInfo = Invoke-AzJson @(
    'acr', 'show', '--name', $registry,
    '--query', '{id:id,loginServer:loginServer,adminUserEnabled:adminUserEnabled}'
)
if ($registryInfo.id -ne $registryId -or $registryInfo.adminUserEnabled) {
    throw 'The expected ACR was not found or ACR admin credentials are enabled.'
}
$identityExists = @(Invoke-AzJson @(
    'identity', 'list', '--resource-group', $group, '--query', "[?name=='$identityName']"
))
$jobExists = @(Invoke-AzJson @(
    'containerapp', 'job', 'list', '--resource-group', $group, '--query', "[?name=='$jobName'].id"
))

if ($TargetFile -and ($Prepare -or $Run)) {
    $apps = @(Invoke-AzJson @('containerapp', 'list', '--resource-group', $group, '--query', '[].name') |
        Where-Object { $_ -in @('ca-sandbox-web', 'ca-sandbox-api', 'ca-sandbox-worker') })
    $migration = @(Invoke-AzJson @('containerapp', 'job', 'list', '--resource-group', $group,
        '--query', "[?name=='job-sandbox-first-migration'].name"))
    if ($apps.Count -or $migration.Count) { throw 'First migration or application creation already began; do not run account bootstrap.' }
}

if ($Prepare) {
    if ($identityExists.Count -ne 0 -or $jobExists.Count -ne 0) {
        throw 'Bootstrap identity or Job already exists. Inspect the partial state; do not overwrite or rerun.'
    }
    $repositories = @(Invoke-AzJson @(
        'acr', 'repository', 'list', '--name', $registry, '--query', "[?@=='$repository']"
    ))
    if ($repositories.Count -ne 0) {
        throw 'The bootstrap image repository already exists. Inspect prior state; do not overwrite or rerun.'
    }
    Invoke-AzNone @('bicep', 'version')
    Invoke-AzNone @('bicep', 'build', '--file', $template, '--stdout')

    $sourceHash = (Get-FileHash (Join-Path $context 'bootstrap.py')).Hash.Substring(0, 12).ToLowerInvariant()
    $dockerHash = (Get-FileHash (Join-Path $context 'Dockerfile')).Hash.Substring(0, 8).ToLowerInvariant()
    $imageTag = "init-$sourceHash-$dockerHash"
    Write-Host "Building isolated bootstrap image tag $imageTag in ACR; no application image is built."
    Invoke-AzNone @(
        'acr', 'build', '--registry', $registry, '--image', "$repository`:$imageTag",
        '--file', (Join-Path $context 'Dockerfile'), $context
    )

    $digest = & az acr manifest show-metadata --registry $registry --name "$repository`:$imageTag" `
        --subscription $subscription --only-show-errors --query digest --output tsv
    if ($LASTEXITCODE -ne 0 -or "$digest" -notmatch '^sha256:[0-9a-f]{64}$') {
        throw 'The pushed bootstrap image digest could not be verified; do not create or start a Job.'
    }
    $image = "$($registryInfo.loginServer)/$repository@$digest"

    $identity = Invoke-AzJson @(
        'identity', 'create', '--name', $identityName, '--resource-group', $group,
        '--location', $location, '--tags', 'project=copilot-sandbox', 'task=aca-cloud-deployment', 'environment=poc',
        '--query', '{id:id,principalId:principalId,clientId:clientId}'
    )
    if ($identity.id -ne $identityId -or [string]::IsNullOrWhiteSpace($identity.principalId)) {
        throw 'Bootstrap identity creation could not be verified.'
    }

    Ensure-RoleAssignment -PrincipalId $identity.principalId -RoleId $acrPullRoleId -Scope $registryId

    Write-Host 'Enter mysqlAdminPassword (existing admin password), appDatabaseUrl and migrationDatabaseUrl only at the Azure CLI secure prompts.'
    Write-Host "Use distinct saved passwords for sandbox_app and sandbox_migrator; both URLs must target ${fqdn}:3306/sandbox."
    Write-Host 'The CLI may repeat secure prompts after what-if confirmation; enter the same complete values each time.'
    Write-Host 'Review ResourceIdOnly what-if: only job-mysql-bootstrap should be created. Secrets are native ACA secrets; no external vault is used.'
    $deploymentArguments = @(
        'deployment', 'group', 'create', '--name', 'mysql-bootstrap-first', '--resource-group', $group,
        '--template-file', $template, '--parameters', "image=$image", "location=$location",
        "environmentName=$environment", "registryName=$registry", "mysqlHost=$fqdn",
        '--mode', 'Incremental', '--confirm-with-what-if', '--what-if-result-format', 'ResourceIdOnly'
    )
    & az @deploymentArguments --subscription $subscription --only-show-errors --output none
    if ($LASTEXITCODE -ne 0) {
        throw 'Bootstrap Job deployment failed or was rejected. Keep resources for review; do not blindly rerun.'
    }

    $createdJob = Get-BootstrapJob
    Assert-BootstrapJob -Job $createdJob
    if ($createdJob.image -ne $image) {
        throw 'The created bootstrap Job image does not match the digest just built.'
    }
    Write-Host 'Bootstrap Job created with zero automatic retries. It has NOT been started.'
    Write-Host "Image: $image"
    Write-Host 'Review native ACA secret names and secretRef bindings, then run -Run -ConfirmSecretsReady once.'
    return
}

if ($Run -or $jobExists.Count -gt 0) {
    if ($identityExists.Count -ne 1 -or $jobExists.Count -ne 1) {
        throw 'The expected bootstrap identity and Job must already exist exactly once.'
    }
    $identity = Invoke-AzJson @(
        'identity', 'show', '--name', $identityName, '--resource-group', $group,
        '--query', '{id:id,principalId:principalId}'
    )
    $job = Get-BootstrapJob
    Assert-BootstrapJob -Job $job
    if ($identity.id -ne $identityId -or [string]::IsNullOrWhiteSpace($identity.principalId)) {
        throw 'Bootstrap identity does not match expectations; do not start.'
    }
    $digest = ($job.image -split '@', 2)[1]
    $registryDigest = Invoke-AzJson @(
        'acr', 'manifest', 'show-metadata', '--registry', $registry,
        '--name', "$repository@$digest", '--query', 'digest'
    )
    if ("$registryDigest" -ne $digest) {
        throw 'Bootstrap image digest could not be confirmed in the expected ACR.'
    }
    $acrAssignments = @(Invoke-AzJson @(
        'role', 'assignment', 'list',
        '--assignee-object-id', $identity.principalId,
        '--scope', $registryId,
        '--query', "[?principalId=='$($identity.principalId)' && roleDefinitionId=='/subscriptions/$subscription/providers/Microsoft.Authorization/roleDefinitions/$acrPullRoleId' && scope=='$registryId']"
    ))
    if ($acrAssignments.Count -ne 1) {
        throw 'ACR pull role is not verified at the expected registry scope.'
    }
    $executions = @(Invoke-AzJson @(
        'containerapp', 'job', 'execution', 'list', '--name', $jobName, '--resource-group', $group
    ))
    if ($executions.Count -ne 0) {
        throw 'A prior or uncertain Job execution exists. Inspect its result and reconcile; do not rerun.'
    }

    if (-not $Run) {
        Write-Host 'Read-only preflight completed; the existing bootstrap Job configuration, image digest and ACR pull role match expectations.'
        Write-Host 'No prior execution was found. No secrets were read back and no Job was started.'
        Write-Host 'Do not rerun -Prepare. Use -Run -ConfirmSecretsReady once to initialize the database accounts.'
        return
    }

    Write-Host 'Starting the one-time database account bootstrap. No schema migration will run.'
    Invoke-AzNone @('containerapp', 'job', 'start', '--name', $jobName, '--resource-group', $group)
    $deadline = (Get-Date).AddMinutes(10)
    do {
        Start-Sleep -Seconds 10
        $executions = @(Invoke-AzJson @(
            'containerapp', 'job', 'execution', 'list', '--name', $jobName, '--resource-group', $group,
            '--query', '[].{name:name,status:properties.status,startTime:properties.startTime}'
        ))
        if ($executions.Count -gt 1) {
            throw 'More than one bootstrap execution exists; stop and reconcile manually.'
        }
        if ($executions.Count -eq 1) {
            $status = "$($executions[0].status)"
            if ($status -eq 'Succeeded') {
                Write-Host 'Bootstrap Job succeeded. Accounts were TLS-verified; inspect logs for the fixed success message only.'
                Write-Host 'Keep both account URLs in your private password manager for later App/Job secrets. After review, have an authorized operator delete this temporary Job and its secrets.'
                return
            }
            if ($status -in @('Failed', 'Stopped', 'Degraded')) {
                throw "Bootstrap Job ended with status $status. Inspect execution and database state; do not rerun."
            }
        }
    } while ((Get-Date) -lt $deadline)
    throw 'Bootstrap Job result is unknown after the bounded wait. Reconcile manually; do not rerun.'
}

Write-Host 'Read-only preflight completed.'
Write-Host 'This workflow uses native ACA Secrets only; no external vault or secret-value readback is used.'
Write-Host 'Use -Prepare and enter the admin password and two account URLs at the secure CLI prompts to create (not start) the manual Job.'
Write-Host 'Review the immutable image and references, then use -Run -ConfirmSecretsReady exactly once.'
