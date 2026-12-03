from pathlib import Path
import shutil
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "azure" / "New-AcaMySql.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

MOCK = r"""
$ErrorActionPreference = 'Stop'
$global:TestGroup = '/subscriptions/66891254-8e6d-4508-8f5d-ff450c6f7194/resourceGroups/rg-sandbox-sea'
$global:TestSubnet = "$global:TestGroup/providers/Microsoft.Network/virtualNetworks/vnet-sandbox-sea/subnets/mysql"
$global:TestNsg = "$global:TestGroup/providers/Microsoft.Network/networkSecurityGroups/vnet-sandbox-sea-mysql-nsg-southeastasia"
function global:az {
    $command = $args -join ' '
    $global:LASTEXITCODE = 0
    if ($command.StartsWith('account show')) {
        '{"id":"66891254-8e6d-4508-8f5d-ff450c6f7194","state":"Enabled","cloud":"AzureCloud"}'; return
    }
    if ($command.StartsWith('group show')) {
        @{id=$global:TestGroup;location='southeastasia';tags=@{project='copilot-sandbox';task='aca-cloud-deployment'}} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('containerapp env show')) { '"Succeeded"'; return }
    if ($command.StartsWith('resource list')) { '[]'; return }
    if ($command.StartsWith('network vnet subnet show')) {
        $nsg = if ($global:TestMode -eq 'unknown-nsg') { "$global:TestNsg-other" } elseif ($global:TestMode -eq 'missing-nsg') { $null } else { $global:TestNsg }
        $ips = if ($global:TestMode -eq 'occupied') { @('existing-resource') } else { @() }
        @{id=$global:TestSubnet;prefix='10.42.2.0/24';nsg=$nsg;route=$null;ipConfigurations=$ips;privateEndpoints=@();serviceEndpoints=@();serviceEndpointPolicies=@();delegations=@('Microsoft.DBforMySQL/flexibleServers')} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('network nsg show')) {
        $rules = if ($global:TestMode -eq 'custom-rule') { @('DenyDatabase') } else { @() }
        $subnets = @($global:TestSubnet.ToUpperInvariant())
        if ($global:TestMode -eq 'shared-nsg') { $subnets += "$global:TestSubnet-other" }
        $task = if ($global:TestMode -eq 'wrong-task') { 'another-task' } else { 'aca-cloud-deployment' }
        @{id=$global:TestNsg;state='Succeeded';tags=@{project='copilot-sandbox';task=$task;environment='poc'};subnets=$subnets;rules=$rules} | ConvertTo-Json -Compress; return
    }
    if ($command.StartsWith('mysql flexible-server list-skus')) {
        '[{"name":"Standard_B1ms","vCores":1,"memoryMb":2048}]'; return
    }
    if ($command.StartsWith('provider show')) { '"Registered"'; return }
    if ($global:TestMode -eq 'deployment-failure') {
        if ($command.StartsWith('bicep version') -or $command.StartsWith('bicep build')) { '{}'; return }
        if ($command.StartsWith('deployment group create')) {
            if ($command -notmatch '--confirm-with-what-if' -or $command -match 'administratorLoginPassword=') {
                throw 'Unsafe deployment parameters.'
            }
            $global:LASTEXITCODE = 13
            return
        }
    }
    throw "Unexpected command, including any mutation: $command"
}
"""


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is required to execute the Azure script tests.")
@pytest.mark.parametrize(
    ("mode", "opt_in", "expected_error"),
    [
        ("reviewed", False, "unapproved NSG"),
        ("unknown-nsg", True, "unapproved NSG"),
        ("missing-nsg", True, "no longer associated"),
        ("custom-rule", True, "configuration changed"),
        ("shared-nsg", True, "configuration changed"),
        ("wrong-task", True, "configuration changed"),
        ("occupied", True, "expected empty"),
        ("reviewed", True, None),
        ("deployment-failure", True, "MySQL deployment failed"),
    ],
)
def test_mysql_preflight_retains_only_explicitly_reviewed_nsg(mode, opt_in, expected_error):
    option = "-UseReviewedMysqlNsg" if opt_in else ""
    if mode == "deployment-failure":
        option += " -Create"
    invocation = f"& '{str(SCRIPT).replace(chr(39), chr(39) * 2)}' {option}"
    expected = expected_error or ""
    command = MOCK + f"""
$global:TestMode = '{mode}'
$caught = $false
try {{ {invocation} }}
catch {{
    if ('{expected}' -eq '' -or -not $_.Exception.Message.Contains('{expected}')) {{ throw }}
    $caught = $true
}}
if ('{expected}' -ne '' -and -not $caught) {{ throw 'Expected protection did not stop preflight.' }}
"""
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
