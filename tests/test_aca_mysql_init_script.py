import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "azure" / "Initialize-AcaMySql.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")
WINDOWS_POWERSHELLS = [
    executable
    for name in ("powershell", "pwsh")
    if (executable := shutil.which(name)) is not None
]

MOCK_PREFLIGHT = r"""
$ErrorActionPreference = 'Stop'
$global:AzCalls = @()
function global:az {
    $command = $args -join ' '
    $global:AzCalls += $command
    $global:LASTEXITCODE = 0
    if ($command.StartsWith('account show')) {
        '{"id":"66891254-8e6d-4508-8f5d-ff450c6f7194","state":"Enabled","cloud":"AzureCloud"}'; return
    }
    if ($command.StartsWith('group show')) {
        '{"id":"/subscriptions/66891254-8e6d-4508-8f5d-ff450c6f7194/resourceGroups/rg-sandbox-sea","location":"southeastasia","tags":{"project":"copilot-sandbox","task":"aca-cloud-deployment"}}'; return
    }
    if ($command.StartsWith('containerapp env show')) { '"Succeeded"'; return }
    if ($command.StartsWith('resource show')) {
        '{"state":"Ready","host":"mysql-sandbox-286c0155.mysql.database.azure.com","public":"Disabled"}'; return
    }
    if ($command.StartsWith('mysql flexible-server parameter show')) { '"ON"'; return }
    if ($command.StartsWith('acr show')) {
        '{"id":"/subscriptions/66891254-8e6d-4508-8f5d-ff450c6f7194/resourceGroups/rg-sandbox-sea/providers/Microsoft.ContainerRegistry/registries/acrsandbox286c0155","loginServer":"acrsandbox286c0155.azurecr.io","adminUserEnabled":false}'; return
    }
    if ($command.StartsWith('identity list') -or $command.StartsWith('containerapp job list')) { '[]'; return }
    throw "Unexpected command: $command"
}
"""


def script_invocation(*arguments):
    quoted = str(SCRIPT).replace("'", "''")
    return f"& '{quoted}' {' '.join(arguments)}"


@pytest.mark.skipif(os.name != "nt", reason="The az.cmd quoting regression is Windows-specific.")
@pytest.mark.parametrize("shell", WINDOWS_POWERSHELLS, ids=lambda shell: Path(shell).stem)
def test_job_metadata_query_survives_native_cmd_launcher(tmp_path, shell):
    (tmp_path / "az.cmd").write_text(
        '@echo off\nif exist "%~dp0az_stub.py" (\n'
        f'  "{sys.executable}" "%~dp0az_stub.py" %*\n'
        ') else (\n  exit /b 3\n)\n',
        encoding="ascii",
    )
    (tmp_path / "az_stub.py").write_text(
        'import json, sys\nprint(json.dumps({"arguments": sys.argv[1:]}))\n',
        encoding="ascii",
    )
    quoted = str(SCRIPT).replace("'", "''")
    command = f"""
$ErrorActionPreference = 'Stop'
$subscription = 'test-subscription'
$jobId = 'test-job-id'
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{quoted}', [ref]$tokens, [ref]$errors)
foreach ($function in $ast.FindAll({{
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -in @('Invoke-AzJson', 'Get-BootstrapJob')
}}, $false)) {{
    Invoke-Expression $function.Extent.Text
}}
Get-BootstrapJob | ConvertTo-Json -Depth 4 -Compress
"""
    environment = dict(os.environ)
    environment["PATH"] = str(tmp_path) + os.pathsep + environment["PATH"]
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env=environment,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    arguments = json.loads(result.stdout)["arguments"]
    query = arguments[arguments.index("--query") + 1]
    assert query.startswith("{id:id,") and query.endswith("}")
    assert "trigger:properties.configuration.triggerType" in query
    assert arguments[arguments.index("--ids") + 1] == "test-job-id"
    assert arguments[arguments.index("--output") + 1] == "json"


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is required to execute the Azure script tests.")
def test_preflight_has_no_key_vault_dependency():
    command = MOCK_PREFLIGHT + f"""
{script_invocation()}
if (@($global:AzCalls | Where-Object {{ $_ -match '^keyvault ' }}).Count -ne 0) {{
    throw 'Preflight must not query Key Vault.'
}}
"""
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(
    POWERSHELL is None or shutil.which("az") is None,
    reason="PowerShell and the installed Azure CLI Bicep compiler are required.",
)
def test_job_template_routes_required_secure_parameters_only_through_native_secrets():
    template = SCRIPT.parents[2] / "infra" / "aca-mysql-bootstrap.bicep"
    quoted = str(template).replace("'", "''")
    result = subprocess.run(
        [
            POWERSHELL, "-NoProfile", "-NonInteractive", "-Command",
            f"az bicep build --file '{quoted}' --stdout --only-show-errors; exit $LASTEXITCODE",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    arm = json.loads(result.stdout)
    secret_parameters = {
        "mysql-bootstrap-admin": "mysqlAdminPassword",
        "mysql-app-database-url": "appDatabaseUrl",
        "mysql-migration-database-url": "migrationDatabaseUrl",
    }
    for parameter in secret_parameters.values():
        assert arm["parameters"][parameter]["type"].lower() == "securestring"
        assert "defaultValue" not in arm["parameters"][parameter]
    assert not arm.get("outputs")
    assert len(arm["resources"]) == 1
    job = arm["resources"][0]
    assert job["type"] == "Microsoft.App/jobs"
    secrets = job["properties"]["configuration"]["secrets"]
    assert {secret["name"] for secret in secrets} == set(secret_parameters)
    for secret in secrets:
        assert "keyVaultUrl" not in secret
        assert secret["value"] == f"[parameters('{secret_parameters[secret['name']]}')]"
    environment = job["properties"]["template"]["containers"][0]["env"]
    assert next(variable["value"] for variable in environment if variable["name"] == "MYSQL_HOST") == "[parameters('mysqlHost')]"
    bindings = {
        "MYSQL_ADMIN_PASSWORD": "mysql-bootstrap-admin",
        "DATABASE_URL": "mysql-app-database-url",
        "MIGRATION_DATABASE_URL": "mysql-migration-database-url",
    }
    for name, secret_name in bindings.items():
        assert next(variable for variable in environment if variable["name"] == name) == {
            "name": name, "secretRef": secret_name,
        }


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is required to execute the Azure script tests.")
def test_execution_requires_secret_readiness_confirmation():
    command = f"""
$global:AzCalled = $false
function global:az {{ $global:AzCalled = $true; throw 'Azure must not be called before confirmation.' }}
$caught = $false
try {{ {script_invocation('-Run')} }}
catch {{
    if (-not $_.Exception.Message.Contains('pass -ConfirmSecretsReady')) {{ throw }}
    $caught = $true
}}
if (-not $caught) {{ throw 'Expected confirmation gate did not stop the script.' }}
if ($global:AzCalled) {{ throw 'Azure was called before the confirmation gate.' }}
"""
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


MOCK_LIFECYCLE = r"""
$ErrorActionPreference = 'Stop'
$global:AzCalls = @()
$global:Started = $false
$global:RoleCreated = $false
$global:GroupId = '/subscriptions/66891254-8e6d-4508-8f5d-ff450c6f7194/resourceGroups/rg-sandbox-sea'
$global:IdentityId = "$global:GroupId/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-mysql-bootstrap"
$global:RegistryId = "$global:GroupId/providers/Microsoft.ContainerRegistry/registries/acrsandbox286c0155"
$global:Digest = 'sha256:' + ('a' * 64)
$global:Job = @{
    id = "$global:GroupId/providers/Microsoft.App/jobs/job-mysql-bootstrap"
    state = 'Succeeded'
    environmentId = "$global:GroupId/providers/Microsoft.App/managedEnvironments/cae-sandbox-sea"
    image = "acrsandbox286c0155.azurecr.io/mysql-bootstrap@$global:Digest"
    containerNames = @('mysql-bootstrap')
    trigger = 'Manual'; retry = 0; timeout = 300; completion = 1; parallelism = 1
    identity = @{ $global:IdentityId = @{} }
    secrets = @(
        @{name='mysql-bootstrap-admin';keyVaultUrl=$null}
        @{name='mysql-app-database-url';keyVaultUrl=$null}
        @{name='mysql-migration-database-url';keyVaultUrl=$null}
    )
    env = @(
        @{name='MYSQL_HOST';value='mysql-sandbox-286c0155.mysql.database.azure.com';secretRef=$null}
        @{name='MYSQL_DATABASE';value='sandbox';secretRef=$null}
        @{name='MYSQL_ADMIN_PASSWORD';value=$null;secretRef='mysql-bootstrap-admin'}
        @{name='DATABASE_URL';value=$null;secretRef='mysql-app-database-url'}
        @{name='MIGRATION_DATABASE_URL';value=$null;secretRef='mysql-migration-database-url'}
    )
}
function global:Start-Sleep {}
function global:az {
    $command = $args -join ' '
    $global:AzCalls += $command
    $global:LASTEXITCODE = 0
    if ($command.StartsWith('account show')) {
        '{"id":"66891254-8e6d-4508-8f5d-ff450c6f7194","state":"Enabled","cloud":"AzureCloud"}'; return
    }
    if ($command.StartsWith('group show')) {
        @{id=$global:GroupId;location='southeastasia';tags=@{project='copilot-sandbox';task='aca-cloud-deployment'}} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('containerapp env show')) { '"Succeeded"'; return }
    if ($command.StartsWith("resource show --ids $global:GroupId/providers/Microsoft.App/jobs/")) {
        if ($command -notmatch 'manualTriggerConfig.replicaCompletionCount' -or
            $command -notmatch 'manualTriggerConfig.parallelism' -or
            $command -match 'secrets:properties.configuration.secrets,') {
            throw 'Job metadata query must use manualTriggerConfig and not read raw secrets.'
        }
        $global:Job | ConvertTo-Json -Depth 8 -Compress; return
    }
    if ($command.StartsWith('resource show')) {
        $state = if ($global:Mode -eq 'stopped') { 'Stopped' } else { 'Ready' }
        @{state=$state;host='mysql-sandbox-286c0155.mysql.database.azure.com';public='Disabled'} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('mysql flexible-server parameter show')) { '"ON"'; return }
    if ($command.StartsWith('acr show')) {
        @{id=$global:RegistryId;loginServer='acrsandbox286c0155.azurecr.io';adminUserEnabled=$false} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('containerapp list') -or $command -like '*job-sandbox-first-migration*') { '[]'; return }
    if ($command.StartsWith('identity list') -or $command.StartsWith('containerapp job list')) {
        if ($global:Phase -eq 'prepare') { '[]' } else { '[{"id":"existing"}]' }
        return
    }
    if ($command.StartsWith('acr repository list')) { '[]'; return }
    if ($command.StartsWith('bicep version') -or $command.StartsWith('bicep build')) { return }
    if ($command.StartsWith('acr build')) { return }
    if ($command.StartsWith('acr manifest show-metadata')) {
        if ($command -match '--output tsv') { $global:Digest } else { $global:Digest | ConvertTo-Json -Compress }
        return
    }
    if ($command.StartsWith('identity create') -or $command.StartsWith('identity show')) {
        @{id=$global:IdentityId;principalId='test-bootstrap-principal'} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('role assignment')) {
        if ($command -notmatch '--scope ' + [regex]::Escape($global:RegistryId) -or
            $command -notmatch '7f951dda-4ed3-4680-a7ca-43fe172d538d') {
            throw 'Only the reviewed ACR pull role may be used.'
        }
        if ($command.StartsWith('role assignment create')) { $global:RoleCreated = $true; return }
        if ($global:Phase -eq 'prepare' -and -not $global:RoleCreated) { '[]' } else { '[{"id":"role-assignment"}]' }
        return
    }
    if ($command.StartsWith('deployment group create')) {
        if ($command -notmatch '--confirm-with-what-if' -or
            $command -notmatch '--what-if-result-format ResourceIdOnly' -or
            $command -match 'mysqlAdminPassword=|appDatabaseUrl=|migrationDatabaseUrl=|--secrets') {
            throw 'Secret values must be prompted, not supplied in argv or full-payload what-if.'
        }
        Write-Output 'ResourceIdOnly WHAT_IF_REVIEW_VISIBLE'
        if ($global:Mode -eq 'deployment-failure') { $global:LASTEXITCODE = 19 }
        return
    }
    if ($command.StartsWith('containerapp job execution list')) {
        if ($global:Mode -eq 'prior-execution') { '[{"name":"old","status":"Succeeded"}]'; return }
        if (-not $global:Started) { '[]'; return }
        $status = if ($global:Mode -eq 'execution-failure') { 'Failed' } else { 'Succeeded' }
        @(@{name='test-execution';status=$status;startTime='test-time'}) | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('containerapp job start')) { $global:Started = $true; return }
    throw "Unexpected command: $command"
}
"""


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is required to execute the Azure script tests.")
@pytest.mark.parametrize(
    ("phase", "mode", "expected_error"),
    [
        ("prepare", "valid", ""),
        ("prepare", "portable", ""),
        ("prepare", "deployment-failure", "Bootstrap Job deployment failed or was rejected"),
        ("run", "valid", ""),
        ("run", "external-secret", "must use the expected native ACA secretRef"),
        ("run", "duplicate-secret", "must use the expected native ACA secretRef"),
        ("run", "plaintext-env", "must use the expected native ACA secretRef"),
        ("run", "wrong-database", "database target does not match"),
        ("run", "retry-enabled", "execution limits"),
        ("run", "prior-execution", "prior or uncertain Job execution"),
        ("run", "execution-failure", "ended with status Failed"),
        ("run", "multiple-containers", "execution limits"),
        ("run", "missing-containers", "execution limits"),
        ("run", "empty-containers", "execution limits"),
        ("check", "valid", ""),
        ("check", "prior-execution", "prior or uncertain Job execution"),
        ("prepare", "stopped", "current state: Stopped"),
    ],
)
def test_native_aca_secrets_lifecycle_and_fail_closed_guards(tmp_path, phase, mode, expected_error):
    option = {"prepare": "-Prepare", "run": "-Run -ConfirmSecretsReady", "check": ""}[phase]
    mock = MOCK_LIFECYCLE
    portable_checks = ""
    if mode == "portable":
        subscription = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        group = "rg-sbxdev-eastus2"
        suffix = hashlib.sha256(f"{subscription}/{group}".encode()).hexdigest()[:8]
        server = f"mysql-sbxdev-{suffix}"
        registry = f"acrsbxdev{suffix}"
        profile = tmp_path / "target.json"
        profile.write_text(json.dumps({"subscriptionId": subscription, "location": "eastus2", "prefix": "sbxdev"}))
        quoted = str(profile).replace("'", "''")
        option += f" -TargetFile '{quoted}'"
        mock = (mock.replace("66891254-8e6d-4508-8f5d-ff450c6f7194", subscription)
                .replace("rg-sandbox-sea", group).replace("cae-sandbox-sea", "cae-sbxdev-eastus2")
                .replace("southeastasia", "eastus2").replace("acrsandbox286c0155", registry)
                .replace("mysql-sandbox-286c0155", server))
        portable_checks = f"""
$deploy = @($global:AzCalls | Where-Object {{ $_ -like 'deployment group create *' }})
if ($deploy.Count -ne 1 -or $deploy[0] -notlike '*environmentName=cae-sbxdev-eastus2*' -or
    $deploy[0] -notlike '*registryName={registry}*' -or $deploy[0] -notlike '*mysqlHost={server}.mysql.database.azure.com*') {{
    throw 'Bootstrap Job does not use the target profile'
}}
"""
    command = mock + f"""
$global:Phase = '{phase}'
$global:Mode = '{mode}'
switch ($global:Mode) {{
    'external-secret' {{ $global:Job.secrets[0].keyVaultUrl = 'https://example.vault.azure.net/secrets/legacy' }}
    'duplicate-secret' {{ $global:Job.secrets[0].name = 'mysql-app-database-url' }}
    'plaintext-env' {{ $global:Job.env[3].value = 'synthetic-not-a-real-secret' }}
    'wrong-database' {{ $global:Job.env[1].value = 'another-database' }}
    'retry-enabled' {{ $global:Job.retry = 1 }}
    'multiple-containers' {{ $global:Job.containerNames = @('mysql-bootstrap', 'unexpected') }}
    'missing-containers' {{ $global:Job.containerNames = $null }}
    'empty-containers' {{ $global:Job.containerNames = @() }}
}}
$caught = $false
try {{ {script_invocation(option)} }}
catch {{
    if ('{expected_error}' -eq '' -or -not $_.Exception.Message.Contains('{expected_error}')) {{ throw }}
    $caught = $true
}}
if ('{expected_error}' -ne '' -and -not $caught) {{ throw 'Expected fail-closed guard did not fire.' }}
if (@($global:AzCalls | Where-Object {{ $_ -match '^keyvault |listSecrets|secret list' }}).Count -ne 0) {{
    throw 'No Key Vault call or secret-value readback is permitted.'
}}
$starts = @($global:AzCalls | Where-Object {{ $_ -match '^containerapp job start ' }}).Count
if ('{phase}' -ne 'run' -or '{mode}' -notin @('valid','execution-failure')) {{
    if ($starts -ne 0) {{ throw 'Job must not be started.' }}
}} elseif ($starts -ne 1) {{ throw 'Expected exactly one Job start.' }}
if ('{mode}' -eq 'deployment-failure' -and
    @($global:AzCalls | Where-Object {{ $_ -match '^resource show .*Microsoft.App/jobs/' }}).Count -ne 0) {{
    throw 'Do not continue or read a successful Job result after a failed deployment.'
}}
{portable_checks}
"""
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    if phase == "prepare" and mode == "valid":
        assert "ResourceIdOnly WHAT_IF_REVIEW_VISIBLE" in result.stdout
    if phase == "check" and mode == "valid":
        assert "No prior execution was found" in result.stdout
