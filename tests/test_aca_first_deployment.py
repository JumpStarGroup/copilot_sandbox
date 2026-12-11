import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

from alembic import command
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import pytest
from sqlalchemy import create_engine, inspect

from backend import cloud_first
from backend.models import Base


ROOT = Path(__file__).resolve().parents[1]
SHELL = shutil.which("pwsh") or shutil.which("powershell")
SHELLS = [path for name in ("powershell", "pwsh") if (path := shutil.which(name))]
SCRIPT = ROOT / "scripts" / "azure" / "Deploy-AcaFirst.ps1"


@pytest.fixture(scope="module")
def nginx_tls_chain_proxy(tmp_path_factory):
    image = os.environ.get("ACA_NGINX_TEST_IMAGE")
    if not image:
        pytest.skip("Set ACA_NGINX_TEST_IMAGE to a locally available Nginx image for TLS integration")
    directory = tmp_path_factory.mktemp("aca-nginx-chain")
    now = datetime.now(timezone.utc)
    issuer_cert = None
    issuer_key = None
    certificates = []
    for level in range(4):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"test-ca-{level}" if level < 3 else "api.test")])
        builder = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(issuer_cert.subject if issuer_cert is not None else name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=level < 3, path_length=2 - level if level < 3 else None), critical=True)
        )
        if level == 3:
            builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName("api.test")]), critical=False)
        certificate = builder.sign(issuer_key or key, hashes.SHA256())
        certificates.append(certificate)
        issuer_key, issuer_cert = key, certificate
    encoding = serialization.Encoding.PEM
    (directory / "trusted.pem").write_bytes(certificates[0].public_bytes(encoding))
    (directory / "server.pem").write_bytes(b"".join(cert.public_bytes(encoding) for cert in reversed(certificates[1:])))
    (directory / "server.key").write_bytes(key.private_bytes(
        encoding, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    template_path = ROOT / "frontend" / "nginx.aca.conf.template"
    template = template_path.read_text().replace("${NGINX_LOCAL_RESOLVERS}", "127.0.0.1")
    template = template.replace("${API_HOST}", "api.test").replace(
        "set $api_upstream https://api.test;", "set $api_upstream https://127.0.0.1:8443;",
    ).replace("/etc/ssl/certs/ca-certificates.crt", "/test/trusted.pem")
    # Share log/limit definitions; vary only the proxy server for the negative controls.
    prefix, server = template.split("server {", 1)
    server = "server {" + server
    variants = [
        server,
        server.replace("listen 8080;", "listen 8081;").replace("proxy_ssl_verify_depth 3;", ""),
        server.replace("listen 8080;", "listen 8082;").replace("proxy_ssl_name api.test;", "proxy_ssl_name wrong.test;"),
        server.replace("listen 8080;", "listen 8083;").replace("/test/trusted.pem", "/etc/ssl/certs/ca-certificates.crt"),
        server.replace("listen 8080;", "listen 8084;").replace("proxy_http_version 1.1;", "proxy_http_version 1.0;"),
    ]
    config = "events {}\nhttp {\n" + prefix + "\n".join(variants) + """
server {
    listen 8443 ssl;
    ssl_certificate /test/server.pem;
    ssl_certificate_key /test/server.key;
    if ($server_protocol != "HTTP/1.1") { return 426 "Upgrade Required"; }
    location /api/health { default_type application/json; return 200 '{"status":"ok","database":"ok"}'; }
}
}
"""
    (directory / "nginx.conf").write_text(config)
    name = f"aca-nginx-tls-test-{uuid.uuid4().hex}"
    nginx_env = [
        arg
        for line in (ROOT / "frontend" / "Dockerfile.aca").read_text().splitlines()
        if line.startswith("ENV NGINX_")
        for arg in ("--env", line.removeprefix("ENV "))
    ]
    def docker(*arguments):
        return subprocess.run(
            ["docker", *arguments], capture_output=True, text=True, timeout=30,
        )
    started = False
    try:
        result = docker("run", "--detach", "--network", "none", "--name", name,
                        "--mount", f"type=bind,source={directory},target=/test,readonly",
                        "--mount", f"type=bind,source={template_path},target=/etc/nginx/templates/default.conf.template,readonly",
                        "--env", "API_HOST=api.test", *nginx_env,
                        image, "nginx", "-c", "/test/nginx.conf", "-g", "daemon off;")
        assert result.returncode == 0, result.stderr
        started = True
        for _ in range(30):
            probe = docker("exec", name, "wget", "-qO-", "http://127.0.0.1:8080/healthz")
            if probe.returncode == 0:
                break
            time.sleep(0.1)
        else:
            pytest.fail(docker("logs", name).stdout + docker("logs", name).stderr)
        yield name, docker
    finally:
        if started:
            removed = docker("rm", "--force", name)
            assert removed.returncode == 0, removed.stderr
        for filename in ("trusted.pem", "server.pem", "server.key", "nginx.conf"):
            (directory / filename).unlink()
        directory.rmdir()


@pytest.mark.parametrize(("port", "status"), [(8080, 200), (8081, 502), (8082, 502), (8083, 502), (8084, 426)])
def test_nginx_validates_multilevel_tls_chain_without_trusting_wrong_host_or_ca(nginx_tls_chain_proxy, port, status):
    name, docker = nginx_tls_chain_proxy
    result = docker("exec", name, "wget", "-SO-", f"http://127.0.0.1:{port}/api/health")
    if status == 200:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == {"status": "ok", "database": "ok"}
    else:
        assert result.returncode != 0
        assert f"{status} " in result.stderr


def test_nginx_validates_resolver_rendered_from_container_dns(nginx_tls_chain_proxy):
    name, docker = nginx_tls_chain_proxy
    resolv = docker("exec", name, "cat", "/etc/resolv.conf")
    assert resolv.returncode == 0, resolv.stderr
    addresses = [line.split()[1] for line in resolv.stdout.splitlines() if line.startswith("nameserver ")]
    assert addresses
    resolvers = " ".join(f"[{address}]" if ":" in address else address for address in addresses)
    config = docker("exec", name, "nginx", "-T")
    assert config.returncode == 0, config.stderr
    assert f"resolver {resolvers} valid=30s ipv6=off;" in config.stdout
    assert "set $api_upstream https://api.test;" in config.stdout


def cloud_database(monkeypatch, user="sandbox_migrator"):
    monkeypatch.setenv("DATABASE_URL", f"mysql+pymysql://{user}:private-password@{cloud_first.HOST}/sandbox")
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "true")
    monkeypatch.delenv("DATABASE_TLS_CA_FILE", raising=False)


@pytest.mark.parametrize("url", [
    "not-a-url-with-private-password",
    f"mysql+pymysql://sandboxadmin:private-password@{cloud_first.HOST}/sandbox",
    "mysql+pymysql://sandbox_migrator:private-password@localhost/sandbox",
    f"mysql+pymysql://sandbox_migrator:private-password@{cloud_first.HOST}/other",
    f"mysql+pymysql://sandbox_migrator:private-password@{cloud_first.HOST}/sandbox?ssl=false",
])
def test_cloud_entrypoint_rejects_wrong_database_without_echoing_url(monkeypatch, url):
    cloud_database(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(sys, "argv", ["cloud_first", "migrate"])
    monkeypatch.setattr(cloud_first, "create_engine", lambda *_args, **_kwargs: pytest.fail("Invalid URL must not connect"))
    with pytest.raises(SystemExit) as failure:
        cloud_first.main()
    assert "private-password" not in str(failure.value)
    assert "configuration rejected" in str(failure.value)


def test_cloud_entrypoint_requires_tls_and_app_user(monkeypatch):
    cloud_database(monkeypatch, "sandbox_app")
    assert cloud_first.database_url("sandbox_app")
    with pytest.raises(cloud_first.ConfigurationError):
        cloud_first.database_url("sandbox_migrator")
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "false")
    with pytest.raises(cloud_first.ConfigurationError, match="TLS_REQUIRED"):
        cloud_first.database_url("sandbox_app")


def test_cloud_entrypoint_validates_url_against_explicit_target_host(monkeypatch):
    cloud_database(monkeypatch)
    host = "mysql-sbxdev-a1234567.mysql.database.azure.com"
    monkeypatch.setenv("MYSQL_HOST", host)
    with pytest.raises(cloud_first.ConfigurationError, match="approved sandbox database"):
        cloud_first.database_url("sandbox_migrator")
    url = f"mysql+pymysql://sandbox_migrator:example-password@{host}:3306/sandbox"
    monkeypatch.setenv("DATABASE_URL", url)
    assert cloud_first.database_url("sandbox_migrator") == url
    monkeypatch.setenv("MYSQL_HOST", "localhost")
    with pytest.raises(cloud_first.ConfigurationError, match="Azure MySQL FQDN"):
        cloud_first.database_url("sandbox_migrator")


def migration_engine(monkeypatch, tmp_path):
    cloud_database(monkeypatch)
    local_url = f"sqlite:///{tmp_path / 'first.db'}"
    engine = create_engine(local_url)
    monkeypatch.setattr(cloud_first, "create_engine", lambda *_args, **_kwargs: engine)
    original_upgrade = command.upgrade

    def local_upgrade(config, revision):
        with monkeypatch.context() as environment:
            environment.setenv("DATABASE_URL", local_url)
            environment.setenv("DATABASE_TLS_REQUIRED", "false")
            original_upgrade(config, revision)

    monkeypatch.setattr(cloud_first.command, "upgrade", local_upgrade)
    return engine


def test_first_migration_creates_current_schema_and_refuses_a_second_run(monkeypatch, tmp_path, capsys):
    engine = migration_engine(monkeypatch, tmp_path)
    cloud_first.migrate()
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    assert "First database migration succeeded at revision 0009_keepalive_rules." in capsys.readouterr().out
    with pytest.raises(cloud_first.ConfigurationError, match="not empty"):
        cloud_first.migrate()
    engine.dispose()


def test_first_migration_refuses_existing_tables_before_alembic(monkeypatch, tmp_path):
    engine = migration_engine(monkeypatch, tmp_path)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE unrelated (id INTEGER)")
    monkeypatch.setattr(cloud_first.command, "upgrade", lambda *_args: pytest.fail("Alembic must not run"))
    with pytest.raises(cloud_first.ConfigurationError, match="not empty"):
        cloud_first.migrate()
    assert inspect(engine).get_table_names() == ["unrelated"]
    engine.dispose()


def test_first_migration_refuses_existing_views_before_alembic(monkeypatch, tmp_path):
    engine = migration_engine(monkeypatch, tmp_path)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE VIEW unrelated AS SELECT 1")
    monkeypatch.setattr(cloud_first.command, "upgrade", lambda *_args: pytest.fail("Alembic must not run"))
    with pytest.raises(cloud_first.ConfigurationError, match="not empty"):
        cloud_first.migrate()
    assert inspect(engine).get_view_names() == ["unrelated"]
    engine.dispose()


def test_cloud_api_requires_distinct_signing_secrets(monkeypatch):
    cloud_database(monkeypatch, "sandbox_app")
    monkeypatch.setenv("APP_SECRET", "same-secret-" * 4)
    monkeypatch.setenv("JWT_SECRET", "same-secret-" * 4)
    monkeypatch.setattr(sys, "argv", ["cloud_first", "api"])
    monkeypatch.setattr(os, "execvp", lambda *_args: pytest.fail("Invalid configuration must not start API"))
    with pytest.raises(SystemExit, match="must be distinct"):
        cloud_first.main()


@pytest.fixture(scope="module")
def compiled_templates():
    if not SHELL or not shutil.which("az"):
        pytest.skip("Installed PowerShell and Azure CLI Bicep compiler required")
    compiled = {}
    for name, template in {"migration": "aca-first-migration", "apps": "aca-first-apps",
                           "foundation": "aca-new-foundation"}.items():
        path = str(ROOT / "infra" / f"{template}.bicep").replace("'", "''")
        result = subprocess.run(
            [SHELL, "-NoProfile", "-NonInteractive", "-Command",
             f"az bicep build --file '{path}' --stdout --only-show-errors; exit $LASTEXITCODE"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        compiled[name] = json.loads(result.stdout)
    return compiled


def test_compiled_apps_keep_ingress_identities_and_secrets_separate(compiled_templates):
    arm = compiled_templates["apps"]
    for name in ("appDatabaseUrl", "appSecret", "jwtSecret", "githubClientSecret"):
        assert arm["parameters"][name]["type"].lower() == "securestring"
        assert "defaultValue" not in arm["parameters"][name]
    resources = {resource["name"]: resource for resource in arm["resources"]}
    assert set(resources) == {"ca-sandbox-api", "ca-sandbox-worker", "ca-sandbox-keepalive", "ca-sandbox-web"}
    api, worker, keepalive, web = (resources[f"ca-sandbox-{name}"] for name in ("api", "worker", "keepalive", "web"))
    assert api["properties"]["configuration"]["ingress"]["external"] is False
    assert web["properties"]["configuration"]["ingress"]["external"] is True
    assert web["properties"]["configuration"]["ingress"]["allowInsecure"] is False
    assert "ingress" not in worker["properties"]["configuration"]
    assert worker["properties"]["template"]["scale"] == {"minReplicas": 1, "maxReplicas": 1}
    assert {item["name"] for item in worker["properties"]["configuration"]["secrets"]} == {"app-database-url"}
    assert "secrets" not in web["properties"]["configuration"]
    assert len({json.dumps(item["identity"]) for item in (api, worker, keepalive, web)}) == 4
    assert web["properties"]["template"]["scale"]["minReplicas"] == 0
    for app in (api, worker):
        container = app["properties"]["template"]["containers"][0]
        assert container["image"] == "[parameters('backendImage')]"
        # Env arrays are composed by ARM; inspect their source variables as well.
        assert arm["variables"]["databaseEnv"][0] == {"name": "DATABASE_URL", "secretRef": "app-database-url"}
        assert "variables('targetDatabaseEnv')" in container["env"]
    assert "mysql-bootstrap-admin" not in json.dumps(arm)


def test_compiled_keepalive_has_independent_identity_and_private_http_probes(compiled_templates):
    arm = compiled_templates["apps"]
    worker = next(resource for resource in arm["resources"] if resource["name"] == "ca-sandbox-worker")
    containers = worker["properties"]["template"]["containers"]
    assert [container["name"] for container in containers] == ["worker"]
    app = next(resource for resource in arm["resources"] if resource["name"] == "ca-sandbox-keepalive")
    keepalive, = app["properties"]["template"]["containers"]
    assert keepalive["name"] == "keepalive"
    assert "ingress" not in app["properties"]["configuration"]
    assert app["properties"]["template"]["scale"]["minReplicas"] == 1
    assert keepalive["probes"] == "[variables('backgroundProbes')]"
    probe_loop = next(item for item in arm["variables"]["copy"] if item["name"] == "backgroundProbes")
    assert probe_loop["input"]["httpGet"] == {"path": "/readyz", "port": 8081, "scheme": "HTTP"}
    assert "exec" not in probe_loop["input"]
    assert keepalive["command"] == ["python", "-m", "backend.keepalive"]
    assert "variables('databaseEnv')" in keepalive["env"]
    assert "variables('azureEnv')" in keepalive["env"]
    worker_identity = containers[0]["env"].split("createObject('name', 'AZURE_MANAGED_IDENTITY_CLIENT_ID'", 1)[1].split(".clientId", 1)[0]
    keepalive_identity = keepalive["env"].split("createObject('name', 'AZURE_MANAGED_IDENTITY_CLIENT_ID'", 1)[1].split(".clientId", 1)[0]
    assert worker_identity != keepalive_identity
    assert "parameters('keepaliveEnabled')" in keepalive["env"]
    assert arm["parameters"]["keepaliveEnabled"]["defaultValue"] is False
    assert {secret["name"] for secret in worker["properties"]["configuration"]["secrets"]} == {"app-database-url"}


def test_compiled_migration_is_manual_and_only_has_ddl_credentials(compiled_templates):
    arm = compiled_templates["migration"]
    assert arm["parameters"]["migrationDatabaseUrl"]["type"].lower() == "securestring"
    job = arm["resources"][0]
    config = job["properties"]["configuration"]
    assert config["triggerType"] == "Manual"
    assert config["replicaRetryLimit"] == 0
    assert config["manualTriggerConfig"] == {"parallelism": 1, "replicaCompletionCount": 1}
    assert {item["name"] for item in config["secrets"]} == {"migration-database-url"}
    container = job["properties"]["template"]["containers"][0]
    assert container["command"] == ["python", "-m", "backend.cloud_first"]
    assert container["args"] == ["migrate"]
    assert container["env"] == "[concat(variables('databaseEnv'), variables('targetDatabaseEnv'))]"
    assert arm["variables"]["databaseEnv"] == [
        {"name": "DATABASE_URL", "secretRef": "migration-database-url"},
        {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
    ]
    assert not arm.get("outputs")
    for template in ("migration", "apps"):
        host_env = compiled_templates[template]["variables"]["targetDatabaseEnv"]
        assert "'MYSQL_HOST', 'value', parameters('mysqlHost')" in host_env


def test_compiled_new_foundation_keeps_db_private_without_vault_or_app(compiled_templates):
    arm = compiled_templates["foundation"]
    resources = {resource["type"]: resource for resource in arm["resources"]}
    assert set(resources) == {
        "Microsoft.Network/virtualNetworks", "Microsoft.ContainerRegistry/registries",
        "Microsoft.OperationalInsights/workspaces", "Microsoft.App/managedEnvironments",
        "Microsoft.Insights/diagnosticSettings", "Microsoft.Resources/deployments",
    }
    vnet = resources["Microsoft.Network/virtualNetworks"]
    assert {subnet["name"]: subnet["properties"]["delegations"][0]["properties"]["serviceName"]
            for subnet in vnet["properties"]["subnets"]} == {
        "aca": "Microsoft.App/environments", "mysql": "Microsoft.DBforMySQL/flexibleServers",
    }
    mysql_template = resources["Microsoft.Resources/deployments"]["properties"]["template"]
    mysql_resources = {resource["type"]: resource for resource in mysql_template["resources"]}
    server = mysql_resources["Microsoft.DBforMySQL/flexibleServers"]
    assert server["properties"]["network"]["publicNetworkAccess"] == "Disabled"
    assert mysql_resources["Microsoft.DBforMySQL/flexibleServers/configurations"]["properties"]["value"] == "ON"
    assert arm["parameters"]["administratorLoginPassword"]["type"].lower() == "securestring"


MOCK = r"""
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.PowerShell.Utility -ErrorAction Stop
$global:Calls = @()
$global:Started = $false
$global:ClockCalls = 0
$global:StagePath = $null
$global:RepairUpdated = $false
$global:RepairPolls = 0
$global:RepairWaits = 0
$global:RepairHealthCalls = 0
$global:Portable = $false
$global:Scope = '/subscriptions/66891254-8e6d-4508-8f5d-ff450c6f7194/resourceGroups/rg-sandbox-sea'
$global:Digest = 'sha256:' + ('a' * 64)
$global:WebDigest = 'sha256:' + ('b' * 64)
$global:TestGroup = '/subscriptions/66891254-8e6d-4508-8f5d-ff450c6f7194/resourceGroups/test-rg/providers/Microsoft.App/sandboxGroups/test-group'
function global:Start-Sleep { if ($global:Phase -eq 'repair') { $global:RepairWaits++ } }
function global:Get-Date { $global:ClockCalls++; ([datetime]'2026-12-01T00:00:00').AddMinutes($global:ClockCalls * 20) }
function global:Invoke-RestMethod {
    if ($global:Phase -eq 'repair') {
        $global:RepairHealthCalls++
        if ($global:Mode -eq 'ingress-404') {
            $failure = [System.Exception]::new('Synthetic Azure error response body')
            $failure | Add-Member -NotePropertyName Response -NotePropertyValue ([pscustomobject]@{StatusCode=404})
            throw $failure
        }
        if ($global:Mode -in @('never-ready','revision-failed','changed-after-update') -or
            ($global:Mode -eq 'delayed-ready' -and $global:RepairPolls -lt 3)) {
            throw 'Health probe ran before the expected revision was ready'
        }
    }
    @{ status='ok'; database='ok' }
}
function global:Invoke-WebRequest { @{ StatusCode=200; Headers=@{'Content-Type'='text/html'} } }
function global:az {
    $a = @($args)
    $call = $a -join ' '
    $global:Calls += $call
    $global:LASTEXITCODE = 0
    function arg($name) { $a[[array]::IndexOf($a, $name) + 1] }
    if ($call -like 'account show *') { return '{"id":"66891254-8e6d-4508-8f5d-ff450c6f7194","state":"Enabled","cloud":"AzureCloud"}' }
    if ($call -like 'group show *') { return '{"location":"southeastasia","tags":{"project":"copilot-sandbox","task":"aca-cloud-deployment"}}' }
    if ($call -like 'containerapp env show *') { return '{"state":"Succeeded","domain":"example.southeastasia.azurecontainerapps.io"}' }
    if ($call -like 'resource show *flexibleServers*') { return '{"state":"Ready","public":"Disabled"}' }
    if ($call -like 'resource show *Microsoft.App/sandboxGroups*') {
        $location = if ($global:Mode -eq 'wrong-group-region') { 'eastus' } else { 'southeastasia' }
        return (@{id=$global:TestGroup;location=$location} | ConvertTo-Json)
    }
    if ($call -like 'mysql flexible-server parameter show *') { return '"ON"' }
    if ($call -like 'acr show *') { return (@{id="$global:Scope/providers/Microsoft.ContainerRegistry/registries/acrsandbox286c0155";host='acrsandbox286c0155.azurecr.io';admin=$false} | ConvertTo-Json) }
    if ($call -like 'containerapp list *') {
        if ($global:Phase -eq 'verify') { return '["ca-sandbox-api","ca-sandbox-worker","ca-sandbox-keepalive","ca-sandbox-web"]' }
        if ($global:Mode -eq 'existing-app') { return '["ca-sandbox-worker"]' }; return '[]'
    }
    if ($call -like 'identity list *' -or $call -like 'containerapp job list *') { return '[]' }
    if ($call -like 'acr repository list *') {
        if ($global:Mode -eq 'existing-artifact') { return '["sandbox-backend"]' }
        return '["mysql-bootstrap"]'
    }
    if ($call -like 'bicep build *') { return '{}' }
    if ($call -like 'acr build *') {
        $global:StagePath = Split-Path (Split-Path (arg '--file'))
        if (@(Get-ChildItem -LiteralPath $global:StagePath -Recurse -Force -File | Where-Object { $_.Name -like '*.env*' }).Count -ne 0) { throw 'A local environment file was staged.' }
        if ($global:Mode -eq 'build-failed') { $global:LASTEXITCODE = 19 }
        return
    }
    if ($call -like 'acr manifest show-metadata *') {
        if ((arg '--name') -like 'sandbox-web*') { return ('"' + $global:WebDigest + '"') }
        return ('"' + $global:Digest + '"')
    }
    if ($call -like 'identity show *' -or $call -like 'identity create *') {
        $name = arg '--name'
        if ((arg '--query') -eq 'principalId') { return ('"' + $name + '-principal"') }
        return (@{id="$global:Scope/providers/Microsoft.ManagedIdentity/userAssignedIdentities/$name";principalId="$name-principal"} | ConvertTo-Json)
    }
    if ($call -like 'role assignment create *') { return }
    if ($call -like 'role assignment list *') {
        $scope = arg '--scope'
        $principal = arg '--assignee-object-id'
        $role = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
        if ($global:Mode -eq 'missing-pull-role') { return '[]' }
        if ($scope -eq $global:TestGroup) {
            if ($global:Mode -eq 'missing-data-role') { return '[]' }
            $role = 'c24cf47c-5077-412d-a19c-45202126392c'
        }
        return (ConvertTo-Json -InputObject @(@{scope=$scope;principalId=$principal;roleDefinitionId="/subscriptions/test/providers/Microsoft.Authorization/roleDefinitions/$role"}))
    }
    if ($call -like 'resource show */executions/*') {
        $image = "acrsandbox286c0155.azurecr.io/sandbox-backend@$global:Digest"
        if ($global:Mode -eq 'invalid-url-image') { $image = 'different-image' }
        return (@{containers=@(@{name='migration';image=$image;command=@('python','-m','backend.cloud_first');args=@('migrate')})} | ConvertTo-Json -Depth 5)
    }
    if ($call -like 'monitor log-analytics workspace show *') { return '"41f5a487-a78b-4e23-9bc4-cab62ac55d1b"' }
    if ($call -like 'monitor log-analytics query *') {
        if ($global:Mode -eq 'invalid-url-no-evidence') { return '[]' }
        $message = 'First deployment configuration rejected: DATABASE_URL is not a valid MySQL URL.'
        if ($global:Mode -eq 'invalid-url-sql-failure' -or
            ($global:Mode -eq 'invalid-url-two-unsafe' -and $call.Contains('job-sandbox-first-migration-second-'))) {
            $message = 'First migration failed (OperationalError, MySQL code 1045); inspect state, do not rerun.'
        }
        return (ConvertTo-Json -InputObject @(@{Message=$message;Image="acrsandbox286c0155.azurecr.io/sandbox-backend@$global:Digest"}))
    }
    if ($call -like 'resource show *Microsoft.App/jobs*') {
        $hash = $global:ExpectedHash
        if ($global:Mode -eq 'changed-source') { $hash = 'wrong-hash' }
        $job = @{
            state='Succeeded';modified='2026-12-01T06:30:00Z';environmentId="$global:Scope/providers/Microsoft.App/managedEnvironments/cae-sandbox-sea"
            tags=@{sourceHash=$hash;webDigest=$global:WebDigest;migrationRevision='0009_keepalive_rules'}
            identities=@{"$global:Scope/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-sandbox-migration"=@{}}
            config=@{triggerType='Manual';replicaRetryLimit=0;replicaTimeout=600;manualTriggerConfig=@{parallelism=1;replicaCompletionCount=1};secrets=@(@{name='migration-database-url'})}
            containers=@(@{name='migration';image="acrsandbox286c0155.azurecr.io/sandbox-backend@$global:Digest";command=@('python','-m','backend.cloud_first');args=@('migrate');env=@(@{name='DATABASE_URL';secretRef='migration-database-url'},@{name='DATABASE_TLS_REQUIRED';value='true'})})
        }
        if ($global:Mode -eq 'tampered-command') { $job.containers[0].args = @('other-command') }
        if ($global:Portable) {
            $mysqlHost = $global:TargetHost
            if ($global:Mode -eq 'wrong-mysql-host') { $mysqlHost = 'mysql-wrong.mysql.database.azure.com' }
            $job.containers[0].env += @{name='MYSQL_HOST';value=$mysqlHost;secretRef=$null}
        }
        if ($global:Mode -eq 'invalid-url-not-saved') { $job.modified = '2026-12-01T04:00:00' }
        return ($job | ConvertTo-Json -Depth 10)
    }
    if ($call -like 'containerapp job execution list *') {
        if ((arg '--name') -eq 'job-mysql-bootstrap') { return '[{"status":"Succeeded","startTime":"2026-12-01T05:21:00Z"}]' }
        if ($global:Mode -like 'invalid-url-*') {
            $history = @(@{name='job-sandbox-first-migration-reviewed';status='Failed';startTime='2026-12-01T05:00:00Z'})
            if ($global:Mode -like 'invalid-url-two-*') {
                $history += @{name='job-sandbox-first-migration-second';status='Failed';startTime='2026-12-01T05:30:00Z'}
            }
            if ($global:Started -or $global:Phase -eq 'deploy' -or $global:Mode -eq 'invalid-url-already-succeeded') {
                $status = if ($global:Mode -eq 'invalid-url-second-failure') { 'Failed' } else { 'Succeeded' }
                $history += @{name='first-execution';status=$status;startTime='2026-12-01T06:00:00Z'}
            }
            if ($global:Mode -eq 'invalid-url-second-failure' -and -not $global:Started -and $global:Phase -ne 'deploy') {
                $history += @{name='second-failure';status='Failed';startTime='2026-12-01T06:00:00Z'}
            }
            return (ConvertTo-Json -InputObject $history)
        }
        if ($global:Mode -eq 'migration-unknown') { return '[]' }
        if ($global:Phase -in @('deploy','verify') -or $global:Mode -eq 'prior-execution' -or $global:Started) {
            $status = 'Succeeded'
            if ($global:Mode -in @('migration-failed','prior-execution')) { $status = 'Failed' }
            return ('[{"name":"first-execution","status":"' + $status + '"}]')
        }
        return '[]'
    }
    if ($call -like 'containerapp job start *') { $global:Started = $true; return }
    if ($call -like 'deployment group create *') { return }
    if ($call -like 'containerapp update *' -and $global:Phase -eq 'repair') {
        if ((arg '--name') -ne 'ca-sandbox-web') { throw 'Repair may update only web' }
        $global:RepairUpdated = $true
        $global:RepairRevision = 'ca-sandbox-web--' + (arg '--revision-suffix')
        return
    }
    if ($call -like 'containerapp revision list *' -and $global:Phase -eq 'repair') {
        $state = 'Provisioned'; $health = 'Healthy'
        if ($global:Mode -eq 'revision-failed') { $state = 'Failed'; $health = 'Unhealthy' }
        if ($global:Mode -eq 'never-ready' -or ($global:Mode -eq 'delayed-ready' -and $global:RepairPolls -lt 3)) {
            $state = 'Provisioning'; $health = 'None'
        }
        return (ConvertTo-Json -InputObject @(@{
            name=$global:RepairRevision;state=$state;health=$health;traffic=100
            image="acrsandbox286c0155.azurecr.io/sandbox-web@$global:WebDigest"
        }))
    }
    if ($call -like 'containerapp show *' -and $global:Phase -eq 'repair') {
        if ((arg '--name') -eq 'ca-sandbox-api') {
            return '{"state":"Succeeded","latest":"api-first","ready":"api-first","external":false,"host":"ca-sandbox-api.internal.example.southeastasia.azurecontainerapps.io"}'
        }
        $revision = 'web-first'
        $image = 'acrsandbox286c0155.azurecr.io/sandbox-web@sha256:7044d23403eb6343b52aff1f63fd04eb30031c77044829c29d82a7125ed782fd'
        if ($global:Mode -eq 'different-web') { $image = 'different-image' }
        if ($global:Mode -eq 'tls-only-web') {
            $image = 'acrsandbox286c0155.azurecr.io/sandbox-web@sha256:6393f3a8766fb985cf733f5d256e63ce5b6ad99e78df070b03f11d16063babd5'
        }
        if ($global:Mode -eq 'http11-web') {
            $image = 'acrsandbox286c0155.azurecr.io/sandbox-web@sha256:b786a4bbacdc2f9622767741c5de48c20a8a502194793c016c5c15b6c41bfc09'
        }
        $ready = $revision
        if ($global:RepairUpdated) {
            $global:RepairPolls++
            $revision = $global:RepairRevision
            $ready = $revision
            if ($global:Mode -eq 'never-ready' -or ($global:Mode -eq 'delayed-ready' -and $global:RepairPolls -lt 3)) {
                $ready = 'web-first'
            }
            if ($global:Mode -eq 'changed-after-update') { $revision = 'unexpected-concurrent-revision' }
            $image = "acrsandbox286c0155.azurecr.io/sandbox-web@$global:WebDigest"
        }
        return (@{
            state='Succeeded';latest=$revision;ready=$ready;tags=@{task='aca-cloud-deployment';sourceHash='original'}
            environmentId="$global:Scope/providers/Microsoft.App/managedEnvironments/cae-sandbox-sea"
            external=$true;port=8080;secrets=@()
            containers=@(@{name='web';image=$image;env=@(@{name='API_HOST';value='ca-sandbox-api.internal.example.southeastasia.azurecontainerapps.io'})})
        } | ConvertTo-Json -Depth 8)
    }
    if ($global:Portable -and $call -like 'containerapp revision list *') {
        $image = if ((arg '--name') -eq 'ca-sandbox-web') { "acrsandbox286c0155.azurecr.io/sandbox-web@$global:WebDigest" } else { "acrsandbox286c0155.azurecr.io/sandbox-backend@$global:Digest" }
        return (ConvertTo-Json -InputObject @(@{name='first';state='Provisioned';health='Healthy';traffic=100;active=$true;image=$image}))
    }
    if ($call -like 'containerapp show *') {
        if (-not $global:Portable) { return '{"state":"Succeeded","latest":"first","ready":"first"}' }
        $result = @{state='Succeeded';latest='first';ready='first';external=$null;host=$null
            environmentId="$global:Scope/providers/Microsoft.App/managedEnvironments/cae-sandbox-sea"
            image="acrsandbox286c0155.azurecr.io/sandbox-backend@$global:Digest"}
        switch (arg '--name') {
            'ca-sandbox-api' { $result.external = $false; $result.host = 'ca-sandbox-api.internal.example.southeastasia.azurecontainerapps.io' }
            'ca-sandbox-web' {
                $result.external = $true; $result.host = 'ca-sandbox-web.example.southeastasia.azurecontainerapps.io'
                $result.image = "acrsandbox286c0155.azurecr.io/sandbox-web@$global:WebDigest"
            }
        }
        return ($result | ConvertTo-Json)
    }
    throw "Unexpected mock Azure operation: $call"
}
"""


@pytest.mark.skipif(SHELL is None, reason="PowerShell required")
@pytest.mark.parametrize("shell", SHELLS, ids=lambda shell: Path(shell).stem)
@pytest.mark.parametrize(("phase", "mode", "error"), [
    ("inspect", "valid", ""),
    ("inspect", "existing-app", ""),
    ("prepare", "valid", ""),
    ("prepare", "build-failed", "Azure operation failed"),
    ("prepare", "existing-artifact", "artifact already exists"),
    ("migrate", "valid", ""),
    ("migrate", "prior-execution", "execution history exists"),
    ("migrate", "migration-failed", "ended Failed"),
    ("migrate", "migration-unknown", "outcome unknown"),
    ("unconfirmed", "valid", "pass -ConfirmSecretsReady"),
    ("migrate", "changed-source", "source hash"),
    ("migrate", "tampered-command", "image or command"),
    ("migrate", "missing-pull-role", "AcrPull assignment"),
    ("deploy", "valid", ""),
    ("deploy", "prior-execution", "successful first migration"),
    ("deploy", "missing-data-role", "data role is missing"),
    ("deploy", "existing-app", "refuses all application updates"),
    ("deploy", "settings-secret", "Use only the keys"),
    ("deploy", "wrong-group-region", "identity or region"),
    ("migrate", "invalid-url-recovery", ""),
    ("deploy", "invalid-url-recovery", ""),
    ("migrate", "invalid-url-no-evidence", "pre-connection URL parse failure evidence"),
    ("migrate", "invalid-url-sql-failure", "pre-connection URL parse failure evidence"),
    ("migrate", "invalid-url-image", "execution image or command"),
    ("migrate", "invalid-url-second-failure", "execution history exists"),
    ("migrate", "invalid-url-already-succeeded", "execution history exists"),
    ("deploy", "invalid-url-second-failure", "successful first migration"),
    ("migrate", "invalid-url-not-saved", "has not been saved since"),
    ("migrate", "invalid-url-two-recovery", ""),
    ("deploy", "invalid-url-two-recovery", ""),
    ("migrate", "invalid-url-two-unsafe", "pre-connection URL parse failure evidence"),
    ("deploy", "invalid-url-two-unsafe", "pre-connection URL parse failure evidence"),
])
def test_first_deployment_guards_and_isolated_source_context(tmp_path, shell, phase, mode, error):
    settings = json.loads((ROOT / "infra" / "aca-first.settings.example.json").read_text())
    settings.update(
        githubClientId="cloud-oauth-id", adminGithubLogins="test-admin",
        sandboxSubscriptionId="66891254-8e6d-4508-8f5d-ff450c6f7194",
        sandboxResourceGroup="test-rg", sandboxGroup="test-group", sandboxRegion="southeastasia",
        sandboxDiskImage="approved-image",
    )
    if mode == "settings-secret":
        settings["appSecret"] = "synthetic-secret-must-not-be-in-settings"
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps(settings))
    script_path = str(SCRIPT).replace("'", "''")
    root_path = str(ROOT).replace("'", "''")
    settings_quoted = str(settings_path).replace("'", "''")
    option = {
        "inspect": "", "prepare": "-Prepare",
        "migrate": "-Migrate -ConfirmSecretsReady",
        "unconfirmed": "-Migrate",
        "deploy": f"-Deploy -SettingsFile '{settings_quoted}'",
    }[phase]
    if mode.startswith("invalid-url-"):
        option += " -InvalidUrlFailureExecution job-sandbox-first-migration-reviewed"
        if mode.startswith("invalid-url-two-"):
            option += ",job-sandbox-first-migration-second"
    command_text = MOCK + f"""
$global:Mode = '{mode}'
$global:Phase = '{phase}'
$root = '{root_path}'
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{script_path}', [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) {{ throw 'PowerShell parse errors' }}
foreach ($function in $ast.FindAll({{
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -in @('Get-SourceFiles','Get-SourceHash')
}}, $false)) {{ Invoke-Expression $function.Extent.Text }}
$global:ExpectedHash = Get-SourceHash -Files @(Get-SourceFiles)
$caught = $false
try {{ & '{script_path}' {option} }}
catch {{
    if (-not '{error}' -or -not $_.Exception.Message.Contains('{error}')) {{ throw }}
    $caught = $true
}}
if ([bool]'{error}' -ne $caught) {{ throw 'Unexpected success/failure outcome' }}
$starts = @($global:Calls | Where-Object {{ $_ -like 'containerapp job start *' }})
$deployments = @($global:Calls | Where-Object {{ $_ -like 'deployment group create *' }})
if ('{phase}' -ne 'migrate' -or '{mode}' -notin @('valid','migration-failed','migration-unknown','invalid-url-recovery','invalid-url-two-recovery')) {{
    if ($starts.Count -ne 0) {{ throw 'Unexpected Job start' }}
}} elseif ($starts.Count -ne 1) {{ throw 'Migration must start exactly once' }}
if ('{phase}' -eq 'inspect' -or '{error}') {{
    if ($deployments.Count -ne 0) {{ throw 'Unexpected ARM deployment' }}
}}
if ($global:StagePath -and (Test-Path -LiteralPath $global:StagePath)) {{ throw 'Owned build context was not cleaned' }}
if (@($global:Calls | Where-Object {{ $_ -match '^keyvault |listSecrets|mysql.*(create|update)|^.*delete ' }}).Count -ne 0) {{ throw 'Unapproved cloud action' }}
"""
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", command_text],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("shell", SHELLS, ids=lambda shell: Path(shell).stem)
@pytest.mark.parametrize(("phase", "mode", "location", "prefix", "error"), [
    ("Plan", "valid", "eastus2", "sbxdev", ""),
    ("Infra", "existing", "westus3", "sbxqa", "already exists"),
    ("Infra", "valid", "eastus2", "sbxdev", ""),
    ("PrepareMigration", "valid", "westus3", "sbxqa", ""),
    ("Migrate", "wrong-mysql-host", "eastus2", "sbxdev", "MySQL host"),
    ("Migrate", "prior-execution", "westus3", "sbxqa", "execution history exists"),
    ("Deploy", "valid", "eastus2", "sbxdev", ""),
    ("Verify", "valid", "westus3", "sbxqa", ""),
])
def test_new_environment_uses_explicit_scope_and_phase_gates(tmp_path, shell, phase, mode, location, prefix, error):
    subscription = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    group = f"rg-{prefix}-{location}"
    suffix = hashlib.sha256(f"{subscription}/{group}".encode()).hexdigest()[:8]
    registry = f"acr{prefix}{suffix}"
    environment = f"cae-{prefix}-{location}"
    server = f"mysql-{prefix}-{suffix}"
    host = f"{server}.mysql.database.azure.com"
    profile = tmp_path / "target profile.json"
    profile.write_text(json.dumps({"subscriptionId": subscription, "location": location, "prefix": prefix}))
    settings_path = tmp_path / "settings.json"
    if phase == "Deploy":
        settings = json.loads((ROOT / "infra" / "aca-first.settings.example.json").read_text())
        settings.update(githubClientId="cloud-oauth-id", adminGithubLogins="test-admin",
                        sandboxSubscriptionId=subscription, sandboxResourceGroup="test-rg",
                        sandboxGroup="test-group", sandboxRegion=location, sandboxDiskImage="approved-image")
        settings_path.write_text(json.dumps(settings))
    entrypoint = SCRIPT.with_name("First-AcaEnvironment.ps1")
    helper = SCRIPT.with_name("AcaFirstTarget.ps1")
    def quoted(path):
        return str(path).replace("'", "''")

    option = {
        "Migrate": "-ConfirmSecretsReady",
        "Deploy": f"-SettingsFile '{quoted(settings_path)}'",
    }.get(phase, "")
    command_text = (MOCK.replace("66891254-8e6d-4508-8f5d-ff450c6f7194", subscription)
                    .replace("rg-sandbox-sea", group).replace("cae-sandbox-sea", environment)
                    .replace("acrsandbox286c0155", registry).replace("southeastasia", location)) + f"""
$global:Portable = $true
$global:TargetHost = '{host}'
$global:Mode = '{mode}'
$global:Phase = '{phase.lower()}'
$root = '{quoted(ROOT)}'
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{quoted(SCRIPT)}', [ref]$null, [ref]$null)
foreach ($function in $ast.FindAll({{
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -in @('Get-SourceFiles','Get-SourceHash')
}}, $false)) {{ Invoke-Expression $function.Extent.Text }}
$global:ExpectedHash = Get-SourceHash -Files @(Get-SourceFiles -Ordinal)
$global:BaseAz = ${{function:az}}
function global:az {{
    $call = $args -join ' '
    if ($call -notlike 'bicep build *' -and $call -notlike '* --subscription {subscription} *') {{
        throw "Unscoped Azure call: $call"
    }}
    switch -Wildcard ($call) {{
        'rest *' {{ $result = '["{location}"]'; break }}
        'group exists *' {{ $result = '{str(mode == "existing").lower()}'; break }}
        'provider show *' {{ $result = '"Registered"'; break }}
        'acr check-name *' {{ $result = '{{"nameAvailable":true}}'; break }}
        'mysql flexible-server list-skus *' {{ $result = '["Standard_B1ms"]'; break }}
        'group create *' {{ $result = "{{`"id`":`"$global:Scope`",`"location`":`"{location}`"}}"; break }}
        'deployment group show *' {{
            $result = '{{"state":"Succeeded","mysqlHost":"{host}","webUrl":"https://ca-sandbox-web.example.{location}.azurecontainerapps.io"}}'
            break
        }}
        default {{ & $global:BaseAz @args; return }}
    }}
    $global:Calls += $call
    $global:LASTEXITCODE = 0
    return $result
}}
. '{quoted(helper)}'
$target = Read-AcaFirstTarget '{quoted(profile)}'
if ($target.Registry -cne '{registry}' -or $target.Server -cne '{server}' -or $target.Environment -cne '{environment}') {{
    throw 'Derived target does not match the selected environment'
}}
$caught = $false
try {{ & '{quoted(entrypoint)}' -TargetFile '{quoted(profile)}' -Phase '{phase}' {option} }}
catch {{
    if (-not '{error}' -or -not $_.Exception.Message.Contains('{error}')) {{ throw }}
    $caught = $true
}}
if ([bool]'{error}' -ne $caught) {{ throw 'Unexpected success/failure outcome' }}
$deploy = @($global:Calls | Where-Object {{ $_ -like 'deployment group create *' }})
$writes = @($global:Calls | Where-Object {{ $_ -match '^(group create|acr build|identity create|role assignment create|deployment group create|containerapp job start)' }})
if ('{phase}' -in @('Plan','Verify','Migrate') -or $caught) {{
    if ($writes.Count) {{ throw 'Unexpected cloud mutation' }}
}} else {{
    if ($deploy.Count -ne 1 -or $deploy[0] -notlike '*--confirm-with-what-if*' -or
        $deploy[0] -notlike '*environmentName={environment}*' -or $deploy[0] -notlike '*registryName={registry}*' -or
        $deploy[0] -notlike '*location={location}*') {{ throw 'Target parameters or human preview missing' }}
    if ('{phase}' -eq 'Infra' -and ($writes.Count -ne 2 -or $deploy[0] -notlike '*serverName={server}*')) {{
        throw 'Infrastructure creation did not stay in its stage'
    }}
    if ('{phase}' -eq 'PrepareMigration' -and ($deploy[0] -notlike '*mysqlHost={host}*' -or $global:Started)) {{
        throw 'Candidate did not pin the MySQL host or unexpectedly started SQL'
    }}
    if ('{phase}' -eq 'Deploy' -and ($writes.Count -ne 1 -or $deploy[0] -notlike '*mysqlHost={host}*' -or
        $deploy[0] -notlike '*sandbox-web@sha256:*' -or $deploy[0] -notlike '*sandbox-backend@sha256:*')) {{
        throw 'Deploy must only create applications using the prepared digest and target'
    }}
}}
if (@($global:Calls | Where-Object {{ $_ -match '^keyvault |listSecrets|administratorLoginPassword=|migrationDatabaseUrl=|appDatabaseUrl=' }}).Count) {{
    throw 'Unexpected credential transport or access'
}}
"""
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", command_text],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(SHELL is None, reason="PowerShell required")
@pytest.mark.parametrize("shell", SHELLS, ids=lambda shell: Path(shell).stem)
@pytest.mark.parametrize(("apply", "mode", "error"), [
    (False, "valid", ""),
    (True, "valid", ""),
    (True, "tls-only-web", ""),
    (True, "http11-web", ""),
    (True, "ingress-404", "returned HTTP 404"),
    (True, "delayed-ready", ""),
    (True, "never-ready", "Timed out"),
    (True, "revision-failed", "failed"),
    (True, "changed-after-update", "changed after"),
    (True, "different-web", "not the known first-deployment"),
    (True, "build-failed", "Azure operation failed"),
])
def test_web_tls_repair_only_updates_known_web_and_never_touches_backend_or_secrets(shell, apply, mode, error):
    script = str(ROOT / "scripts" / "azure" / "Repair-AcaWebTls.ps1").replace("'", "''")
    command_text = MOCK + f"""
$global:Mode = '{mode}'
$global:Phase = 'repair'
$caught = $false
try {{ & '{script}' {'-Apply' if apply else ''} }}
catch {{
    if (-not '{error}' -or -not $_.Exception.Message.Contains('{error}')) {{ throw }}
    $caught = $true
}}
if ([bool]'{error}' -ne $caught) {{ throw 'Unexpected repair outcome' }}
$updates = @($global:Calls | Where-Object {{ $_ -like 'containerapp update *' }})
$expected = if (${str(apply).lower()} -and '{mode}' -notin @('different-web','build-failed')) {{ 1 }} else {{ 0 }}
if ($updates.Count -ne $expected) {{ throw 'Incorrect web update count' }}
if ('{mode}' -in @('delayed-ready','never-ready') -and $global:RepairWaits -eq 0) {{ throw 'Readiness must wait without writing again' }}
if ('{mode}' -in @('never-ready','revision-failed','changed-after-update') -and $global:RepairHealthCalls -ne 0) {{ throw 'Failed rollout must not run success probes' }}
if (@($global:Calls | Where-Object {{
    $_ -match '^deployment |^identity |^role |^keyvault |listSecrets|secret set|job start|^.*delete ' -or
    ($_ -like 'acr build *' -and $_ -notlike '*sandbox-web:*')
}}).Count -ne 0) {{ throw 'Repair exceeded web-only scope' }}
if ($global:StagePath -and (Test-Path -LiteralPath $global:StagePath)) {{ throw 'Build stage leaked' }}
"""
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", command_text],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
