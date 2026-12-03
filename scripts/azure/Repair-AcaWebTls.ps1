[CmdletBinding()]
param([switch]$Apply)

. (Join-Path $PSScriptRoot 'Deploy-AcaFirst.ps1')

$expectedImages = @(
    "$registryHost/sandbox-web@sha256:7044d23403eb6343b52aff1f63fd04eb30031c77044829c29d82a7125ed782fd",
    "$registryHost/sandbox-web@sha256:6393f3a8766fb985cf733f5d256e63ce5b6ad99e78df070b03f11d16063babd5",
    "$registryHost/sandbox-web@sha256:b786a4bbacdc2f9622767741c5de48c20a8a502194793c016c5c15b6c41bfc09"
)
$api = Read-Az @('containerapp', 'show', '--name', 'ca-sandbox-api', '--resource-group', $group,
    '--query', '{state:properties.provisioningState,latest:properties.latestRevisionName,ready:properties.latestReadyRevisionName,external:properties.configuration.ingress.external,host:properties.configuration.ingress.fqdn}')
if ($api.state -ne 'Succeeded' -or -not $api.latest -or $api.latest -ne $api.ready -or
    $api.external -ne $false -or
    $api.host -cne "ca-sandbox-api.internal.$($environment.domain)") {
    throw 'The internal API is not the expected ready first-deployment target; no repair will run.'
}

function Read-WebRepairTarget {
    Read-Az @('containerapp', 'show', '--name', 'ca-sandbox-web', '--resource-group', $group,
        '--query', '{state:properties.provisioningState,latest:properties.latestRevisionName,ready:properties.latestReadyRevisionName,tags:tags,environmentId:properties.environmentId,external:properties.configuration.ingress.external,port:properties.configuration.ingress.targetPort,secrets:properties.configuration.secrets[].name,containers:properties.template.containers[].{name:name,image:image,env:env[].{name:name,value:value,secretRef:secretRef}}}')
}

$web = Read-WebRepairTarget
$containers = @($web.containers)
if ($web.state -ne 'Succeeded' -or -not $web.latest -or $web.latest -ne $web.ready -or
    $web.environmentId -ne $environmentId -or $web.external -ne $true -or $web.port -ne 8080 -or
    @($web.secrets | Where-Object { $_ }).Count -ne 0 -or $containers.Count -ne 1 -or
    $containers[0].name -cne 'web' -or $containers[0].image -cnotin $expectedImages) {
    throw 'Web is not the known first-deployment proxy failure candidate. Stop; do not overwrite another revision.'
}
$expectedImage = $containers[0].image
$variables = @($containers[0].env)
if ($variables.Count -ne 1 -or $variables[0].name -cne 'API_HOST' -or $variables[0].value -cne $api.host) {
    throw 'Web proxy configuration differs from the diagnosed target; no repair will run.'
}
Write-Host "Verified web-only proxy repair target: $($web.latest). API/worker/database/secrets will not be changed."
if (-not $Apply) {
    Write-Host 'Read-only check completed. -Apply builds one frontend-only image in ACR and updates only ca-sandbox-web.'
    return
}

$allFiles = @(Get-SourceFiles)
$files = @($allFiles | Where-Object { $_ -eq '.dockerignore' -or $_.StartsWith('frontend\') })
$sourceHash = Get-SourceHash -Files $allFiles
$webHash = Get-SourceHash -Files $files
$suffix = "tlsdepth-$($webHash.Substring(0, 12))-$([guid]::NewGuid().ToString('N').Substring(0, 8))"
$stage = Join-Path ([IO.Path]::GetTempPath()) ("sandbox-web-tls-" + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $stage
try {
    foreach ($file in $files) {
        $destination = Join-Path $stage $file
        $null = New-Item -ItemType Directory -Path (Split-Path $destination) -Force
        Copy-Item -LiteralPath (Join-Path $root $file) -Destination $destination
    }
    if ((Get-SourceHash -Files $files -SourceRoot $stage) -cne $webHash) {
        throw 'Frontend changed during staging; no image will be built.'
    }
    Write-Az @('acr', 'build', '--registry', $registry, '--platform', 'linux/amd64',
        '--image', "sandbox-web:$suffix", '--file', (Join-Path $stage 'frontend\Dockerfile.aca'), $stage)
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force
}
$digest = Read-Az @('acr', 'manifest', 'show-metadata', '--registry', $registry,
    '--name', "sandbox-web:$suffix", '--query', 'digest')
if ("$digest" -notmatch '^sha256:[0-9a-f]{64}$') { throw 'New web image digest could not be verified; no app update.' }
$current = Read-WebRepairTarget
if ($current.latest -cne $web.latest -or $current.containers[0].image -cne $expectedImage -or
    ($current | ConvertTo-Json -Depth 10 -Compress) -cne ($web | ConvertTo-Json -Depth 10 -Compress)) {
    throw 'Web changed during image build; preserve the image and inspect before updating.'
}
$tags = @($web.tags.PSObject.Properties | Where-Object { $_.Name -notin @('sourceHash', 'webTlsSourceHash') } |
    ForEach-Object { "$($_.Name)=$($_.Value)" })
$tags += @("sourceHash=$sourceHash", "webTlsSourceHash=$webHash")
Write-Az (@('containerapp', 'update', '--name', 'ca-sandbox-web', '--resource-group', $group,
    '--image', "$registryHost/sandbox-web@$digest", '--revision-suffix', $suffix, '--tags') + $tags)
$expectedRevision = "ca-sandbox-web--$suffix"
$newImage = "$registryHost/sandbox-web@$digest"
$verified = $false
for ($attempt = 0; $attempt -lt 60; $attempt++) {
    $updated = Read-WebRepairTarget
    if ($updated.latest -cnotin @($web.latest, $expectedRevision) -or
        @($updated.containers).Count -ne 1 -or
        $updated.containers[0].image -cnotin @($expectedImage, $newImage)) {
        throw 'Web changed after update; preserve state and inspect the concurrent change.'
    }
    $revision = @(Read-Az @('containerapp', 'revision', 'list', '--name', 'ca-sandbox-web',
        '--resource-group', $group, '--query',
        '[].{name:name,state:properties.provisioningState,health:properties.healthState,traffic:properties.trafficWeight,image:properties.template.containers[0].image}') |
        Where-Object { $_.name -ceq $expectedRevision })
    if ($updated.state -in @('Failed', 'Canceled') -or $revision.Count -gt 1 -or
        ($revision.Count -eq 1 -and $revision[0].state -in @('Failed', 'Deprovisioned'))) {
        throw "Updated web revision failed: $expectedRevision. Preserve state; no retry or rollback."
    }
    if ($updated.state -eq 'Succeeded' -and $updated.latest -ceq $expectedRevision -and
        $updated.ready -ceq $expectedRevision -and $updated.containers[0].image -ceq $newImage -and
        $revision.Count -eq 1 -and $revision[0].state -eq 'Provisioned' -and
        $revision[0].health -eq 'Healthy' -and $revision[0].traffic -eq 100 -and
        $revision[0].image -ceq $newImage) {
        $verified = $true
        break
    }
    if ($attempt -lt 59) {
        Write-Host "Waiting for $expectedRevision to become healthy and serve traffic (read-only check $($attempt + 1)/60)."
        Start-Sleep -Seconds 5
    }
}
if (-not $verified) {
    throw "Timed out waiting for $expectedRevision. Update was submitted; preserve state and inspect, do not rerun -Apply."
}
try {
    $health = Invoke-RestMethod -Uri "$publicUrl/api/health" -TimeoutSec 30
} catch {
    $response = $_.Exception.PSObject.Properties['Response']
    if ($response -and $response.Value) {
        throw "Web revision $expectedRevision is ready, but HTTPS /api/health returned HTTP $([int]$response.Value.StatusCode). Inspect routing; do not rerun -Apply."
    }
    throw
}
if ($health.status -ne 'ok' -or $health.database -ne 'ok') { throw 'HTTPS API/database health still fails; stop and inspect.' }
$page = Invoke-WebRequest -UseBasicParsing -Uri $publicUrl -TimeoutSec 30
if ($page.StatusCode -ne 200 -or $page.Headers['Content-Type'] -notmatch 'text/html') {
    throw 'Website HTML check failed after TLS repair.'
}
Write-Host "Web proxy repair verified: $publicUrl ; API/database healthy. GitHub login and business acceptance remain manual."
