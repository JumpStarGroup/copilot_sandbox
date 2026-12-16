[CmdletBinding(DefaultParameterSetName = 'Inspect')]
param(
    [Parameter(Mandatory, ParameterSetName = 'Prepare')][switch]$Prepare,
    [Parameter(Mandatory, ParameterSetName = 'Migrate')][switch]$Migrate,
    [Parameter(Mandatory, ParameterSetName = 'Deploy')][switch]$Deploy,
    [Parameter(Mandatory, ParameterSetName = 'Verify')][switch]$Verify,
    [Parameter(ParameterSetName = 'Migrate')][switch]$ConfirmSecretsReady,
    [Parameter(ParameterSetName = 'Migrate')]
    [Parameter(ParameterSetName = 'Deploy')]
    [Parameter(ParameterSetName = 'Verify')]
    [ValidatePattern('^job-sandbox-first-migration-[a-z0-9]+$')]
    [string[]]$InvalidUrlFailureExecution,
    [Parameter(Mandatory, ParameterSetName = 'Deploy')][string]$SettingsFile,
    [string]$TargetFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:AZURE_CORE_COLLECT_TELEMETRY = 'false'
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'
if ($Migrate -and -not $ConfirmSecretsReady) {
    throw 'Confirm the migration Job secret is the sandbox_migrator URL, then pass -ConfirmSecretsReady.'
}
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$subscription = '66891254-8e6d-4508-8f5d-ff450c6f7194'
$group = 'rg-sandbox-sea'
$location = 'southeastasia'
$environmentName = 'cae-sandbox-sea'
$serverName = 'mysql-sandbox-286c0155'
$workspaceName = 'log-sandbox-sea'
$registry = 'acrsandbox286c0155'
$targetParameters = @()
if ($TargetFile) {
    if ($InvalidUrlFailureExecution) { throw 'Legacy PoC recovery is not available for a new target.' }
    . (Join-Path $PSScriptRoot 'AcaFirstTarget.ps1')
    $target = Read-AcaFirstTarget $TargetFile
    $subscription = $target.Subscription
    $group = $target.Group
    $location = $target.Location
    $environmentName = $target.Environment
    $serverName = $target.Server
    $workspaceName = $target.Workspace
    $registry = $target.Registry
    $targetParameters = @("location=$location", "environmentName=$environmentName",
        "registryName=$registry", "mysqlHost=$serverName.mysql.database.azure.com")
}
$scope = "/subscriptions/$subscription/resourceGroups/$group"
$environmentId = "$scope/providers/Microsoft.App/managedEnvironments/$environmentName"
$registryId = "$scope/providers/Microsoft.ContainerRegistry/registries/$registry"
$registryHost = "$registry.azurecr.io"
$jobName = 'job-sandbox-first-migration'
$identityPrefix = "$scope/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-sandbox-"
$pullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
$dataRole = 'c24cf47c-5077-412d-a19c-45202126392c'
$roles = @('migration', 'api', 'worker', 'keepalive', 'web')
$appNames = @('ca-sandbox-api', 'ca-sandbox-worker', 'ca-sandbox-keepalive', 'ca-sandbox-web')

function Read-Az {
    param([string[]]$Arguments)
    $result = & az @Arguments --subscription $subscription --only-show-errors --output json
    if ($LASTEXITCODE -ne 0) { throw "Azure read failed: $($Arguments[0]); stop and inspect." }
    if ([string]::IsNullOrWhiteSpace(($result -join "`n"))) { return $null }
    # Explicit return enumerates JSON arrays correctly in Windows PowerShell 5.
    return (($result -join "`n") | ConvertFrom-Json)
}

function Write-Az {
    param([string[]]$Arguments)
    & az @Arguments --subscription $subscription --only-show-errors --output none
    if ($LASTEXITCODE -ne 0) { throw "Azure operation failed: $($Arguments[0]); no automatic retry or cleanup." }
}

function Get-SourceFiles {
    param([switch]$Ordinal)
    $relative = @('requirements.txt', 'alembic.ini', '.dockerignore', 'infra\aca-release-gate.sql', 'backend\Dockerfile',
        'frontend\Dockerfile.aca', 'frontend\nginx.aca.conf.template',
        'frontend\package.json', 'frontend\package-lock.json', 'frontend\index.html')
    $relative += @(Get-ChildItem -LiteralPath (Join-Path $root 'frontend') -File |
        Where-Object { $_.Name -match '^vite\.config\.(js|ts)$' } |
        ForEach-Object { $_.FullName.Substring($root.Length + 1) })
    foreach ($directory in @('backend', 'migrations', 'frontend\src', 'frontend\public')) {
        $path = Join-Path $root $directory
        if (-not (Test-Path -LiteralPath $path -PathType Container)) {
            if ($directory -eq 'frontend\public') { continue }
            throw "Required source directory missing: $directory"
        }
        $relative += @(Get-ChildItem -LiteralPath $path -File -Recurse | Where-Object {
            $_.FullName -notmatch '\\(__pycache__|node_modules|dist)\\' -and
            $_.Name -notlike '.env*' -and $_.Name -notlike '*.env*' -and
            $_.Extension -in @('.py', '.js', '.jsx', '.ts', '.tsx', '.css', '.svg', '.png', '.jpg', '.jpeg', '.ico', '.woff', '.woff2', '.json')
        } | ForEach-Object { $_.FullName.Substring($root.Length + 1) })
    }
    if ($Ordinal) {
        $paths = [string[]]($relative | Select-Object -Unique)
        [array]::Sort($paths, [StringComparer]::Ordinal)
        return $paths
    }
    $relative | Sort-Object -Unique
}

function Get-SourceHash {
    param([string[]]$Files, [string]$SourceRoot = $root)
    $entries = @($Files | ForEach-Object {
        $path = Join-Path $SourceRoot $_
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Source file missing: $_" }
        "$($_.Replace('\', '/')) $((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash)"
    })
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes(($entries -join "`n")))).Replace('-', '').ToLowerInvariant()
    } finally { $sha.Dispose() }
}

function Assert-PullRole {
    param($Identity)
    $assignments = @(Read-Az @('role', 'assignment', 'list', '--scope', $registryId,
        '--assignee-object-id', $Identity.principalId,
        '--query', '[].{scope:scope,roleDefinitionId:roleDefinitionId,principalId:principalId}'))
    $matching = @($assignments | Where-Object {
        $_.scope -eq $registryId -and $_.principalId -eq $Identity.principalId -and
        $_.roleDefinitionId -match "/roleDefinitions/$pullRole$"
    })
    if ($matching.Count -ne 1) { throw 'The exact ACR AcrPull assignment could not be verified.' }
}

function Read-Candidate {
    $job = Read-Az @('resource', 'show', '--ids', "$scope/providers/Microsoft.App/jobs/$jobName",
        '--api-version', '2025-01-01', '--query',
        '{state:properties.provisioningState,modified:systemData.lastModifiedAt,environmentId:properties.environmentId,tags:tags,identities:identity.userAssignedIdentities,config:properties.configuration.{triggerType:triggerType,replicaRetryLimit:replicaRetryLimit,replicaTimeout:replicaTimeout,manualTriggerConfig:manualTriggerConfig,secrets:secrets[].{name:name,keyVaultUrl:keyVaultUrl}},containers:properties.template.containers[].{name:name,image:image,command:command,args:args,env:env[].{name:name,secretRef:secretRef,value:value}}}')
    # ARM GET returns secret metadata, not values; never use the listSecrets operation.
    $containers = @($job.containers)
    if ($job.state -ne 'Succeeded' -or $job.environmentId -ne $environmentId -or
        $job.tags.sourceHash -cne $sourceHash -or $job.tags.migrationRevision -cne '0009_keepalive_rules' -or
        $job.tags.webDigest -notmatch '^sha256:[0-9a-f]{64}$' -or
        @($job.identities.PSObject.Properties.Name).Count -ne 1 -or
        "$identityPrefix`migration" -notin @($job.identities.PSObject.Properties.Name) -or
        $job.config.triggerType -ne 'Manual' -or $job.config.replicaRetryLimit -ne 0 -or
        $job.config.replicaTimeout -ne 600 -or $job.config.manualTriggerConfig.parallelism -ne 1 -or
        $job.config.manualTriggerConfig.replicaCompletionCount -ne 1 -or $containers.Count -ne 1) {
        throw 'Migration candidate, source hash, identity or execution limits differ; stop, do not overwrite.'
    }
    $container = $containers[0]
    if ($container.name -cne 'migration' -or
        $container.image -notmatch "^$([regex]::Escape($registryHost))/sandbox-backend@sha256:[0-9a-f]{64}$" -or
        ($container.command -join '|') -cne 'python|-m|backend.cloud_first' -or
        ($container.args -join '|') -cne 'migrate') {
        throw 'Migration image or command does not match the reviewed first deployment.'
    }
    $variables = @($container.env)
    $databaseVariable = @($variables | Where-Object { $_.name -ceq 'DATABASE_URL' })
    $tlsVariable = @($variables | Where-Object { $_.name -ceq 'DATABASE_TLS_REQUIRED' })
    $secrets = @($job.config.secrets)
    $variableCount = 2
    if ($TargetFile) {
        $variableCount++
        $hostVariable = @($variables | Where-Object { $_.name -ceq 'MYSQL_HOST' })
        if ($hostVariable.Count -ne 1 -or $hostVariable[0].value -cne "$serverName.mysql.database.azure.com" -or
            $hostVariable[0].secretRef) { throw 'Migration MySQL host does not match the target profile.' }
    }
    if ($variables.Count -ne $variableCount -or $databaseVariable.Count -ne 1 -or $tlsVariable.Count -ne 1 -or
        $databaseVariable[0].secretRef -cne 'migration-database-url' -or
        $tlsVariable[0].value -cne 'true' -or $secrets.Count -ne 1 -or
        $secrets[0].name -cne 'migration-database-url') {
        throw 'Migration must use the single native secretRef and required TLS.'
    }
    if ($secrets[0].PSObject.Properties['keyVaultUrl'] -and $secrets[0].keyVaultUrl) {
        throw 'External vault references are not allowed.'
    }
    if ($databaseVariable[0].PSObject.Properties['value'] -and $databaseVariable[0].value) {
        throw 'Plaintext database environment variables are not allowed.'
    }
    foreach ($image in @($container.image, "$registryHost/sandbox-web@$($job.tags.webDigest)")) {
        $reference = $image.Substring($registryHost.Length + 1)
        $digest = Read-Az @('acr', 'manifest', 'show-metadata', '--registry', $registry, '--name', $reference, '--query', 'digest')
        if ("$digest" -cne ($image -split '@', 2)[1]) { throw 'Candidate ACR digest could not be verified.' }
    }
    $job
}

function Read-Executions {
    param([string[]]$ExcludeVerifiedFailure = @())
    @(Read-Az @('containerapp', 'job', 'execution', 'list', '--name', $jobName,
        '--resource-group', $group, '--query', '[].{name:name,status:properties.status,startTime:properties.startTime}') |
        Where-Object { $_.name -cnotin $ExcludeVerifiedFailure })
}

function ConvertTo-UtcTimestamp {
    param($Value)
    if ($Value -is [datetime]) {
        if ($Value.Kind -eq [DateTimeKind]::Unspecified) {
            return [datetimeoffset]([datetime]::SpecifyKind($Value, [DateTimeKind]::Utc))
        }
        return [datetimeoffset]($Value.ToUniversalTime())
    }
    return [datetimeoffset]::Parse([string]$Value,
        [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::AssumeUniversal)
}

function Assert-InvalidUrlFailure {
    param([object[]]$History, $Candidate, [string]$ExecutionName)
    $failed = @($History | Where-Object { $_.name -ceq $ExecutionName })
    if ($failed.Count -ne 1 -or $failed[0].status -cne 'Failed') {
        throw 'The specified URL failure must be an existing Failed execution; no recovery is allowed.'
    }
    $failedStart = ConvertTo-UtcTimestamp $failed[0].startTime
    if (@($History | Where-Object {
        $_.name -cnotin $InvalidUrlFailureExecution -and (ConvertTo-UtcTimestamp $_.startTime) -le $failedStart
    }).Count -ne 0) { throw 'The URL failure must precede every other migration execution.' }
    if ($Migrate) {
        $modified = ConvertTo-UtcTimestamp $Candidate.modified
        if ($modified -le $failedStart) {
            throw 'The migration Job has not been saved since this failure. Save its corrected migration-database-url before retrying.'
        }
    }
    $execution = Read-Az @('resource', 'show', '--ids',
        "$scope/providers/Microsoft.App/jobs/$jobName/executions/$ExecutionName",
        '--api-version', '2025-01-01', '--query',
        '{containers:properties.template.containers[].{name:name,image:image,command:command,args:args}}')
    $containers = @($execution.containers)
    if ($containers.Count -ne 1 -or $containers[0].name -cne 'migration' -or
        $containers[0].image -cne $Candidate.containers[0].image -or
        ($containers[0].command -join '|') -cne 'python|-m|backend.cloud_first' -or
        ($containers[0].args -join '|') -cne 'migrate') {
        throw 'Failed execution image or command differs from the candidate; no recovery is allowed.'
    }
    $workspace = Read-Az @('monitor', 'log-analytics', 'workspace', 'show',
        '--workspace-name', $workspaceName, '--resource-group', $group, '--query', 'customerId')
    $workspaceId = [guid]::Parse($workspace).ToString()
    $query = "ContainerAppConsoleLogs | where TimeGenerated > ago(7d) | where JobName == '$jobName' and ContainerName == 'migration' and ContainerGroupName startswith '$ExecutionName-' | project Message=Log,Image=ContainerImage"
    $logs = @(Read-Az @('monitor', 'log-analytics', 'query', '--workspace', $workspaceId,
        '--analytics-query', $query, '--timespan', 'P7D'))
    # Only this exact entrypoint failure proves that no connection or SQL was attempted.
    if ($logs.Count -ne 1 -or
        $logs[0].Message -cne 'First deployment configuration rejected: DATABASE_URL is not a valid MySQL URL.' -or
        $logs[0].Image -cne $Candidate.containers[0].image) {
        throw 'Exact pre-connection URL parse failure evidence is unavailable; no recovery is allowed.'
    }
    Write-Host "Verified pre-connection URL failure: $ExecutionName. History is retained; no SQL retry is authorized."
}

function Read-Settings {
    $settings = Get-Content -LiteralPath $SettingsFile -Raw | ConvertFrom-Json
    $expected = @('githubClientId', 'adminGithubLogins', 'sandboxSubscriptionId', 'sandboxResourceGroup',
        'sandboxGroup', 'sandboxRegion', 'sandboxDiskImage', 'sandboxDiskImagePublic',
        'sandboxCpu', 'sandboxMemory', 'sandboxIdleSeconds')
    if (@(Compare-Object @($settings.PSObject.Properties.Name | Sort-Object) @($expected | Sort-Object)).Count -ne 0) {
        throw 'Use only the keys from aca-first.settings.example.json; this is not a secret or .env file.'
    }
    foreach ($key in $expected[0..6]) {
        if ($settings.$key -isnot [string] -or [string]::IsNullOrWhiteSpace($settings.$key) -or
            $settings.$key -match 'REPLACE|[\r\n]') { throw "Set the non-secret setting: $key" }
    }
    $parsedId = [guid]::Empty
    if (-not [guid]::TryParse($settings.sandboxSubscriptionId, [ref]$parsedId) -or
        $settings.sandboxResourceGroup -notmatch '^[a-zA-Z0-9._-]{1,90}$' -or
        $settings.sandboxGroup -notmatch '^[a-zA-Z0-9._-]{1,255}$' -or
        $settings.sandboxRegion -notmatch '^[a-z0-9]+$' -or
        $settings.sandboxDiskImagePublic -isnot [bool] -or
        ($settings.sandboxIdleSeconds -isnot [int] -and $settings.sandboxIdleSeconds -isnot [long]) -or
        $settings.sandboxIdleSeconds -lt 1 -or
        $settings.sandboxCpu -isnot [string] -or $settings.sandboxMemory -isnot [string] -or
        ([string]::IsNullOrEmpty($settings.sandboxCpu) -ne [string]::IsNullOrEmpty($settings.sandboxMemory))) {
        throw 'Non-secret Sandbox settings are invalid; CPU and memory must be both set or both empty.'
    }
    $settings
}

Write-Host "Target: $subscription / $group / $location. First creation only; no updates or automatic retries."
$account = Read-Az @('account', 'show', '--query', '{id:id,state:state}')
if ($account.id -ne $subscription -or $account.state -ne 'Enabled') { throw 'Approved subscription is not Enabled.' }
$resourceGroup = Read-Az @('group', 'show', '--name', $group, '--query', '{location:location,tags:tags}')
if ($resourceGroup.location -ne $location -or $resourceGroup.tags.project -ne 'copilot-sandbox' -or
    $resourceGroup.tags.task -ne 'aca-cloud-deployment') { throw 'Resource group is outside the approved task scope.' }
$environment = Read-Az @('containerapp', 'env', 'show', '--name', $environmentName, '--resource-group', $group,
    '--query', '{state:properties.provisioningState,domain:properties.defaultDomain}')
if ($environment.state -ne 'Succeeded' -or $environment.domain -notmatch '^[a-z0-9.-]+\.azurecontainerapps\.io$') {
    throw 'The approved ACA environment/domain could not be verified.'
}
$publicUrl = "https://ca-sandbox-web.$($environment.domain)"
Write-Host "Website: $publicUrl"
Write-Host "Cloud OAuth callback: $publicUrl/api/auth/callback"
$mysql = Read-Az @('resource', 'show', '--ids', "$scope/providers/Microsoft.DBforMySQL/flexibleServers/$serverName",
    '--api-version', '2024-12-30', '--query', '{state:properties.state,public:properties.network.publicNetworkAccess}')
if ($mysql.state -ne 'Ready' -or $mysql.public -ne 'Disabled') { throw 'Private MySQL must be Ready; public access must remain Disabled.' }
$tls = Read-Az @('mysql', 'flexible-server', 'parameter', 'show', '--resource-group', $group,
    '--server-name', $serverName, '--name', 'require_secure_transport', '--query', 'value')
if ("$tls".ToUpperInvariant() -ne 'ON') { throw 'MySQL TLS is not required.' }
$acr = Read-Az @('acr', 'show', '--name', $registry, '--query', '{id:id,host:loginServer,admin:adminUserEnabled}')
if ($acr.id -ne $registryId -or $acr.host -ne $registryHost -or $acr.admin) { throw 'ACR scope or authentication is unexpected.' }
$apps = @(Read-Az @('containerapp', 'list', '--resource-group', $group, '--query', '[].name') |
    Where-Object { $_ -in $appNames })
if (-not ($Prepare -or $Migrate -or $Deploy -or $Verify)) {
    Write-Host "Read-only prerequisites completed. Existing target applications: $($apps.Count). No .env file was read."
    if ($apps.Count -gt 0) {
        Write-Host 'Target applications already exist. Do not rerun Prepare, Migrate or Deploy; verify health or diagnose the existing deployment.'
    } else {
        Write-Host 'Next: -Prepare; then -Migrate -ConfirmSecretsReady; then -Deploy -SettingsFile <non-secret JSON>.'
    }
    return
}
if ($apps.Count -gt 0 -and -not $Verify) { throw 'A target application already exists. This script refuses all application updates; inspect partial deployment.' }
$files = @(Get-SourceFiles -Ordinal:([bool]$TargetFile))
$sourceHash = Get-SourceHash $files
Write-Host "Working-tree source hash: $sourceHash ($($files.Count) allowlisted files; no .env, Git, tests or evidence)."

if ($Prepare) {
    $bootstrap = @(Read-Az @('containerapp', 'job', 'execution', 'list', '--name', 'job-mysql-bootstrap',
        '--resource-group', $group, '--query', '[].{status:properties.status,startTime:properties.startTime}') |
        Sort-Object startTime -Descending)
    if ($bootstrap.Count -eq 0 -or $bootstrap[0].status -ne 'Succeeded' -or ($TargetFile -and $bootstrap.Count -ne 1)) {
        throw 'Account bootstrap must have a confirmed successful execution; for new targets exactly one execution is allowed.'
    }
    $identities = @(Read-Az @('identity', 'list', '--resource-group', $group, '--query', '[].name'))
    $jobs = @(Read-Az @('containerapp', 'job', 'list', '--resource-group', $group, '--query', '[].name'))
    $repositories = @(Read-Az @('acr', 'repository', 'list', '--name', $registry))
    if ($jobName -in $jobs -or @($roles | Where-Object { "id-sandbox-$_" -in $identities }).Count -gt 0 -or
        'sandbox-backend' -in $repositories -or 'sandbox-web' -in $repositories) {
        throw 'A first-deployment artifact already exists; preserve and inspect partial state, do not overwrite.'
    }
    foreach ($file in @('aca-first-migration.bicep', 'aca-first-apps.bicep')) {
        $null = & az bicep build --file (Join-Path $root "infra\$file") --stdout --only-show-errors
        if ($LASTEXITCODE -ne 0) { throw 'Bicep compilation failed; no resources were created.' }
    }
    Write-Host 'Prepare builds two images, creates five identities with registry-scoped AcrPull, and creates (not starts) one migration Job.'
    $stage = Join-Path ([IO.Path]::GetTempPath()) ("sandbox-first-" + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $stage
    try {
        foreach ($file in $files) {
            $destination = Join-Path $stage $file
            $null = New-Item -ItemType Directory -Path (Split-Path $destination) -Force
            Copy-Item -LiteralPath (Join-Path $root $file) -Destination $destination
        }
        if ((Get-SourceHash -Files $files -SourceRoot $stage) -cne $sourceHash) {
            throw 'Source changed while staging; no image will be built.'
        }
        $tag = "first-$($sourceHash.Substring(0, 20))"
        Write-Az @('acr', 'build', '--registry', $registry, '--platform', 'linux/amd64', '--image', "sandbox-backend:$tag", '--file', (Join-Path $stage 'backend\Dockerfile'), $stage)
        Write-Az @('acr', 'build', '--registry', $registry, '--platform', 'linux/amd64', '--image', "sandbox-web:$tag", '--file', (Join-Path $stage 'frontend\Dockerfile.aca'), $stage)
    } finally {
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
    $backendDigest = Read-Az @('acr', 'manifest', 'show-metadata', '--registry', $registry, '--name', "sandbox-backend:$tag", '--query', 'digest')
    $webDigest = Read-Az @('acr', 'manifest', 'show-metadata', '--registry', $registry, '--name', "sandbox-web:$tag", '--query', 'digest')
    if ("$backendDigest" -notmatch '^sha256:[0-9a-f]{64}$' -or "$webDigest" -notmatch '^sha256:[0-9a-f]{64}$') {
        throw 'Built image digests could not be verified.'
    }
    foreach ($role in $roles) {
        $identity = Read-Az @('identity', 'create', '--name', "id-sandbox-$role", '--resource-group', $group,
            '--location', $location, '--tags', 'project=copilot-sandbox', 'task=aca-cloud-deployment', 'environment=poc',
            '--query', '{id:id,principalId:principalId}')
        if ($identity.id -ne "$identityPrefix$role" -or [string]::IsNullOrWhiteSpace($identity.principalId)) { throw 'Created identity does not match expected scope.' }
        Write-Az @('role', 'assignment', 'create', '--assignee-object-id', $identity.principalId,
            '--assignee-principal-type', 'ServicePrincipal', '--role', $pullRole, '--scope', $registryId)
        Assert-PullRole $identity
        if ($role -in @('api', 'worker')) {
            Write-Host "Data role required for id-sandbox-$role principal $($identity.principalId), at the approved TEST Sandbox Group only."
        }
    }
    Write-Host "Enter the saved sandbox_migrator URL for $serverName.mysql.database.azure.com at the migrationDatabaseUrl secure prompt."
    Write-Host 'The secure prompt may repeat after ResourceIdOnly what-if; enter the same complete value. Only one new Job is expected.'
    $arguments = @('deployment', 'group', 'create', '--name', 'sandbox-first-migration', '--resource-group', $group,
        '--template-file', (Join-Path $root 'infra\aca-first-migration.bicep'), '--parameters',
        "backendImage=$registryHost/sandbox-backend@$backendDigest", "webDigest=$webDigest", "sourceHash=$sourceHash") + $targetParameters + @(
        '--mode', 'Incremental', '--confirm-with-what-if', '--what-if-result-format', 'ResourceIdOnly')
    Write-Az $arguments
    $null = Read-Candidate
    Write-Host 'Migration Job prepared, NOT started. Run -Migrate -ConfirmSecretsReady once.'
    return
}

$candidate = Read-Candidate
$executions = @(Read-Executions)
if ($InvalidUrlFailureExecution) {
    if (@($InvalidUrlFailureExecution | Sort-Object -Unique).Count -ne $InvalidUrlFailureExecution.Count) {
        throw 'Specify each URL failure execution only once.'
    }
    foreach ($executionName in $InvalidUrlFailureExecution) {
        Assert-InvalidUrlFailure -History $executions -Candidate $candidate -ExecutionName $executionName
    }
    $executions = @($executions | Where-Object { $_.name -cnotin $InvalidUrlFailureExecution })
}
foreach ($role in $roles) {
    $identity = Read-Az @('identity', 'show', '--name', "id-sandbox-$role", '--resource-group', $group,
        '--query', '{id:id,principalId:principalId}')
    if ($identity.id -ne "$identityPrefix$role" -or [string]::IsNullOrWhiteSpace($identity.principalId)) { throw 'Identity does not match task scope.' }
    Assert-PullRole $identity
}
if ($Migrate) {
    if ($executions.Count -ne 0) { throw 'Migration execution history exists. Do not retry; inspect SQL and execution state.' }
    Write-Az @('containerapp', 'job', 'start', '--name', $jobName, '--resource-group', $group)
    $deadline = (Get-Date).AddMinutes(12)
    do {
        Start-Sleep -Seconds 10
        $executions = @(Read-Executions -ExcludeVerifiedFailure $InvalidUrlFailureExecution)
        if ($executions.Count -gt 1) { throw 'Multiple migration executions detected; reconcile manually.' }
        if ($executions.Count -eq 1) {
            if ($executions[0].status -eq 'Succeeded') {
                Write-Host 'First migration succeeded: schema 0009_keepalive_rules and expected tables verified. Applications have NOT been deployed.'
                return
            }
            if ($executions[0].status -in @('Failed', 'Stopped', 'Degraded')) {
                throw "First migration ended $($executions[0].status); do not retry or deploy applications."
            }
        }
    } while ((Get-Date) -lt $deadline)
    throw 'Migration outcome unknown after bounded wait; do not retry or deploy.'
}
if ($executions.Count -ne 1 -or $executions[0].status -ne 'Succeeded') {
    throw 'Exactly one successful first migration execution is required before application creation.'
}
if (-not $Verify) {
    $settings = Read-Settings
    $groupScope = "/subscriptions/$($settings.sandboxSubscriptionId)/resourceGroups/$($settings.sandboxResourceGroup)/providers/Microsoft.App/sandboxGroups/$($settings.sandboxGroup)"
    $targetGroup = Read-Az @('resource', 'show', '--ids', $groupScope, '--query', '{id:id,location:location}')
    if ($targetGroup.id -ne $groupScope -or $targetGroup.location -ne $settings.sandboxRegion) {
        throw 'The target Sandbox Group identity or region does not match the non-secret settings.'
    }
    foreach ($role in @('api', 'worker')) {
        $identity = Read-Az @('identity', 'show', '--name', "id-sandbox-$role", '--resource-group', $group, '--query', 'principalId')
        $assignments = @(Read-Az @('role', 'assignment', 'list', '--assignee-object-id', "$identity", '--scope', $groupScope,
            '--query', '[].{scope:scope,roleDefinitionId:roleDefinitionId,principalId:principalId}'))
        if (@($assignments | Where-Object { $_.scope -eq $groupScope -and $_.principalId -eq "$identity" -and
            $_.roleDefinitionId -match "/roleDefinitions/$dataRole$" }).Count -ne 1) {
            throw "The approved test-Group data role is missing for id-sandbox-$role. Assign it explicitly at that Group only; no application was created."
        }
    }
    Write-Host 'Secure prompts: appDatabaseUrl is the sandbox_app URL; appSecret and jwtSecret are distinct new cloud secrets (32+ characters); githubClientSecret belongs to the CLOUD OAuth App.'
    Write-Host 'No .env is loaded. Secure prompts may repeat after what-if. Expect only four new target applications.'
    $arguments = @('deployment', 'group', 'create', '--name', 'sandbox-first-apps', '--resource-group', $group,
        '--template-file', (Join-Path $root 'infra\aca-first-apps.bicep'), '--parameters',
        "backendImage=$($candidate.containers[0].image)", "webImage=$registryHost/sandbox-web@$($candidate.tags.webDigest)",
        "sourceHash=$sourceHash", "settings=@$((Resolve-Path -LiteralPath $SettingsFile).Path)") + $targetParameters + @(
        '--mode', 'Incremental', '--confirm-with-what-if', '--what-if-result-format', 'ResourceIdOnly')
    Write-Az $arguments
}
if ($Verify -and $apps.Count -ne $appNames.Count) { throw 'Verify requires all four first-release applications; inspect partial state.' }
foreach ($name in $appNames) {
    $expectedImage = if ($name -eq 'ca-sandbox-web') { "$registryHost/sandbox-web@$($candidate.tags.webDigest)" } else { $candidate.containers[0].image }
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        $app = Read-Az @('containerapp', 'show', '--name', $name, '--resource-group', $group,
            '--query', '{state:properties.provisioningState,latest:properties.latestRevisionName,ready:properties.latestReadyRevisionName,image:properties.template.containers[0].image,environmentId:properties.environmentId,external:properties.configuration.ingress.external,host:properties.configuration.ingress.fqdn}')
        if (($TargetFile -or $Verify) -and ($app.image -cne $expectedImage -or $app.environmentId -ne $environmentId)) {
            throw "Application $name does not match the prepared image or ACA environment."
        }
        if ($app.state -eq 'Succeeded' -and $app.latest -and $app.latest -ceq $app.ready) {
            if (-not ($TargetFile -or $Verify)) { break }
            if (($name -eq 'ca-sandbox-web' -and ($app.external -ne $true -or "https://$($app.host)" -cne $publicUrl)) -or
                ($name -eq 'ca-sandbox-api' -and ($app.external -ne $false -or $app.host -notlike '*.internal.*')) -or
                ($name -in @('ca-sandbox-worker', 'ca-sandbox-keepalive') -and $app.host)) { throw "Unexpected ingress for $name." }
            $revision = @(Read-Az @('containerapp', 'revision', 'list', '--name', $name, '--resource-group', $group,
                '--query', '[].{name:name,state:properties.provisioningState,health:properties.healthState,traffic:properties.trafficWeight,active:properties.active,image:properties.template.containers[0].image}') |
                Where-Object { $_.name -ceq $app.latest })
            if ($revision.Count -gt 1 -or ($revision.Count -eq 1 -and $revision[0].state -in @('Failed','Deprovisioned'))) {
                throw "Revision verification failed for $name; preserve state and inspect."
            }
            if ($revision.Count -eq 1 -and $revision[0].state -eq 'Provisioned' -and $revision[0].active -eq $true -and
                $revision[0].health -eq 'Healthy' -and $revision[0].image -ceq $expectedImage -and
                ($name -ne 'ca-sandbox-web' -or $revision[0].traffic -eq 100)) { break }
        }
        if ($app.state -in @('Failed','Canceled') -or $attempt -eq 59) {
            throw "Application $name is not ready. Preserve the deployment and use -Verify after inspecting; do not redeploy."
        }
        if ($attempt -eq 0) { Write-Host "Waiting for $name to become healthy (read-only polling)." }
        Start-Sleep -Seconds 5
    }
}
try {
    if ($TargetFile -or $Verify) {
        $probe = Invoke-WebRequest -UseBasicParsing -Uri "$publicUrl/healthz" -TimeoutSec 30 -MaximumRedirection 0
        if ($probe.StatusCode -ne 200) { throw 'Public HTTPS /healthz did not return 200.' }
    }
    $health = Invoke-RestMethod -Uri "$publicUrl/api/health" -TimeoutSec 30 -MaximumRedirection 0
    if ($health.status -ne 'ok' -or $health.database -ne 'ok') { throw 'Public HTTPS API/database health check did not pass.' }
    $page = Invoke-WebRequest -UseBasicParsing -Uri $publicUrl -TimeoutSec 30 -MaximumRedirection 0
    if ($page.StatusCode -ne 200 -or $page.Headers['Content-Type'] -notmatch 'text/html') { throw 'Public website HTML check did not pass.' }
} catch {
    $response = $_.Exception.PSObject.Properties['Response']
    if ($response -and $response.Value) {
        throw "First-release HTTPS probe returned HTTP $([int]$response.Value.StatusCode). Inspect routing and use -Verify; do not redeploy."
    }
    throw
}
Write-Host "First deployment passed HTTPS HTML and API/database health checks: $publicUrl"
Write-Host 'GitHub login, roles and approved PAT/Sandbox/client-session acceptance are still manual. No safe-update or Actions workflow is enabled.'
