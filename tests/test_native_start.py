import os
from pathlib import Path
import shutil
import socket
import subprocess
from types import SimpleNamespace
from urllib.request import ProxyHandler, build_opener

import pytest
from flask import Flask, jsonify

from backend.configuration import (
    AZURE_KEYS, DATABASE_KEYS, ConfigurationError, component_environment, load_local_settings, redact,
)
from scripts import native, start


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def native_file(tmp_path):
    def write(**overrides):
        config = {
            "RUN_MODE": "native",
            "DATABASE_URL": "mysql+pymysql://dev:synthetic-db-secret@127.0.0.1:3306/sandbox_test_native",
            "APP_SECRET": "synthetic-app-secret-" * 2,
            "JWT_SECRET": "synthetic-jwt-secret-" * 2,
            "GITHUB_CLIENT_ID": "synthetic-client",
            "GITHUB_CLIENT_SECRET": "synthetic-oauth-secret",
            "ADMIN_GITHUB_LOGINS": "native-test-reviewer",
            "AZURE_REGION": "synthetic-region",
            "AZURE_SUBSCRIPTION_ID": "synthetic-subscription",
            "AZURE_RESOURCE_GROUP": "synthetic-rg",
            "AZURE_SANDBOX_GROUP": "synthetic-group",
            "AZURE_SANDBOX_DISK_IMAGE": "synthetic-image",
            "AZURE_TENANT_ID": "synthetic-tenant",
            "AZURE_CLIENT_ID": "synthetic-identity",
            "AZURE_CLIENT_SECRET": "synthetic-cloud-secret",
        }
        config.update(overrides)
        path = tmp_path / ".env"
        path.write_text("\n".join(f"{key}='{value}'" for key, value in config.items()), encoding="utf-8")
        return path
    return write


def test_unified_config_uses_file_gates_without_expanding_or_inheriting_secrets(native_file, monkeypatch):
    monkeypatch.setenv("APP_SECRET", "wrong-shared-secret")
    monkeypatch.setenv("PAT_ACTIVATION_AVAILABLE", "true")
    monkeypatch.setenv("PAT_RENEWAL_AVAILABLE", "true")
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "shared-cloud-secret")
    monkeypatch.setenv("MYSQL_ROOT_PASSWORD", "shared-database-secret")
    monkeypatch.setenv("VITE_API_PROXY_TARGET", "https://not-the-local-api.example")
    monkeypatch.setenv("SHARED_SECRET", "must-not-expand")
    monkeypatch.setenv("DOCKER_CONTEXT", "synthetic-container-context")
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:2376")
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "synthetic-container-project")
    path = native_file(
        PAT_ACTIVATION_AVAILABLE="true", PAT_RENEWAL_AVAILABLE="true",
        AZURE_CLIENT_SECRET="file-cloud-secret",
        APP_SECRET="literal-${SHARED_SECRET}-xxxxxxxxxxxxxxxx",
    )
    config = load_local_settings(ROOT, str(path))
    env = component_environment(config, "api")
    assert env["APP_SECRET"] == "literal-${SHARED_SECRET}-xxxxxxxxxxxxxxxx"
    assert env["PUBLIC_BASE_URL"] == "http://127.0.0.1:8080"
    assert env["COOKIE_SECURE"] == "false"
    assert env["APPROVAL_ONLY"] == "false"
    assert env["PAT_ACTIVATION_AVAILABLE"] == env["PAT_RENEWAL_AVAILABLE"] == "true"
    assert env["AZURE_CLIENT_SECRET"] == "file-cloud-secret"
    assert "MYSQL_ROOT_PASSWORD" not in env
    assert "VITE_API_PROXY_TARGET" not in env
    assert "RUN_MODE" not in env
    worker = component_environment(config, "worker")
    assert worker["AZURE_CLIENT_SECRET"] == "file-cloud-secret"
    assert not {"APP_SECRET", "JWT_SECRET", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"} & worker.keys()
    migration = component_environment(config, "migration")
    assert migration["DATABASE_URL"] == config["DATABASE_URL"]
    assert "AZURE_CLIENT_SECRET" not in migration and "APP_SECRET" not in migration
    for component in (env, worker, migration):
        assert not {"DOCKER_CONTEXT", "DOCKER_HOST", "COMPOSE_PROJECT_NAME"} & component.keys()
    assert os.environ["APP_SECRET"] == "wrong-shared-secret"


def test_wechat_key_is_independent_redacted_and_only_reaches_api_worker(native_file, monkeypatch):
    from cryptography.fernet import Fernet

    key = Fernet.generate_key().decode()
    monkeypatch.setenv("WECHAT_QR_KEY", "not-from-config-file")
    config = load_local_settings(ROOT, str(native_file(WECHAT_BINDING_AVAILABLE="true", WECHAT_QR_KEY=key)))
    for role in ("api", "worker"):
        environment = component_environment(config, role)
        assert environment["WECHAT_QR_KEY"] == key
        assert environment["WECHAT_BINDING_AVAILABLE"] == "true"
    assert "WECHAT_QR_KEY" not in component_environment(config, "migration")
    assert key not in redact(f"failure: {key}", config)
    with pytest.raises(ConfigurationError, match="WECHAT_QR_KEY"):
        load_local_settings(ROOT, str(native_file(WECHAT_BINDING_AVAILABLE="true")))
    with pytest.raises(ConfigurationError, match="independent"):
        load_local_settings(ROOT, str(native_file(WECHAT_BINDING_AVAILABLE="true", WECHAT_QR_KEY=key, DEVICE_CODE_KEY=key)))


@pytest.mark.parametrize("overrides", [
    {},
    {"AZURE_AUTH_MODE": "managed_identity", "AZURE_MANAGED_IDENTITY_CLIENT_ID": "worker-managed-id"},
])
def test_keepalive_reuses_worker_database_and_azure_settings(native_file, overrides):
    settings = load_local_settings(ROOT, str(native_file(CONDITIONAL_KEEPALIVE_ENABLED="true", **overrides)))
    worker = component_environment(settings, "worker")
    keepalive = component_environment(settings, "keepalive")
    for key in AZURE_KEYS | DATABASE_KEYS:
        assert keepalive.get(key) == worker.get(key)
    assert not {"APP_SECRET", "JWT_SECRET", "GITHUB_CLIENT_SECRET"} & keepalive.keys()


def test_legacy_keepalive_identity_is_warned_and_not_used(native_file):
    with pytest.warns(UserWarning, match=r"KEEPALIVE_AZURE_\* settings are ignored"):
        settings = load_local_settings(ROOT, str(native_file(
            CONDITIONAL_KEEPALIVE_ENABLED="true", KEEPALIVE_AZURE_CLIENT_ID="obsolete-client",
            KEEPALIVE_AZURE_CLIENT_SECRET="obsolete-secret",
        )))
    keepalive = component_environment(settings, "keepalive")
    assert keepalive["AZURE_CLIENT_ID"] == settings["AZURE_CLIENT_ID"]
    assert keepalive["AZURE_CLIENT_SECRET"] == settings["AZURE_CLIENT_SECRET"]
    assert "obsolete-secret" not in keepalive.values()
    assert "obsolete-secret" not in redact("obsolete-secret", settings)


@pytest.mark.parametrize("url", [
    "not a database URL", "sqlite:///test.db",
    "mysql+pymysql://dev:secret@cloud.example/sandbox_test_native",
    "mysql+pymysql://dev@127.0.0.1/sandbox_test_native",
])
def test_native_rejects_nonlocal_or_invalid_database_without_echoing_it(native_file, url):
    with pytest.raises(native.NativeStartError, match="DATABASE_URL") as caught:
        load_local_settings(ROOT, str(native_file(DATABASE_URL=url)))
    assert url not in str(caught.value)


def test_unified_file_requires_run_mode_and_rejects_malformed_configuration(native_file):
    with pytest.raises(ConfigurationError, match="RUN_MODE"):
        load_local_settings(ROOT, str(native_file(RUN_MODE="")))
    path = native_file()
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\nBROKEN='unterminated")
    with pytest.raises(native.NativeStartError, match="invalid dotenv syntax"):
        load_local_settings(ROOT, str(path))


@pytest.mark.parametrize("override,error", [
    ({"AZURE_REGION": ""}, "AZURE_REGION"),
    ({"AZURE_CLIENT_SECRET": ""}, "AZURE_CLIENT_SECRET"),
    ({"AZURE_SANDBOX_DISK_IMAGE": ""}, "AZURE_SANDBOX_DISK_IMAGE"),
    ({"ADMIN_GITHUB_LOGINS": ""}, "ADMIN_GITHUB_LOGINS"),
    ({"RUN_MODE": "azure"}, "RUN_MODE"),
    ({"PAT_ACTIVATION_AVAILABLE": "yes"}, "PAT_ACTIVATION_AVAILABLE"),
    ({"PAT_RENEWAL_AVAILABLE": "true"}, "PAT_RENEWAL_AVAILABLE"),
    ({"APPROVAL_ONLY": "true"}, "APPROVAL_ONLY"),
    ({"AZURE_AUTH_MODE": "cli"}, "AZURE_AUTH_MODE"),
    ({"AZURE_SANDBOX_API_VERSION": "not-supported"}, "API_VERSION"),
    ({"AZURE_SANDBOX_CPU": "1000m"}, "supplied together"),
    ({"AZURE_SANDBOX_IDLE_SECONDS": "zero"}, "positive integer"),
    ({"AZURE_SANDBOX_IDLE_SECONDS": "0"}, "supported range"),
    ({"WEB_PORT": "65536"}, "supported range"),
    ({"WEB_PORT": "5000"}, "must differ"),
    ({"PUBLIC_BASE_URL": "https://deployment.example"}, "PUBLIC_BASE_URL"),
    ({"COOKIE_SECURE": "true"}, "COOKIE_SECURE"),
])
def test_unified_configuration_fails_explicitly(native_file, override, error):
    with pytest.raises(ConfigurationError, match=error):
        load_local_settings(ROOT, str(native_file(**override)))


def test_empty_options_use_shared_defaults_and_managed_identity_needs_no_client_secret(native_file):
    config = load_local_settings(ROOT, str(native_file(
        AZURE_AUTH_MODE="managed_identity", AZURE_TENANT_ID="", AZURE_CLIENT_ID="", AZURE_CLIENT_SECRET="",
        AZURE_SANDBOX_IDLE_SECONDS="", AZURE_SANDBOX_API_VERSION="", PAT_ACTIVATION_AVAILABLE="",
        PAT_RENEWAL_AVAILABLE="", AZURE_SANDBOX_DISK_IMAGE_PUBLIC="", WEB_PORT="5187",
    )))
    assert config["AZURE_SANDBOX_IDLE_SECONDS"] == "1800"
    assert config["AZURE_SANDBOX_API_VERSION"] == "2026-09-01-preview"
    assert config["AZURE_SANDBOX_DISK_IMAGE_PUBLIC"] == "true"
    assert config["PAT_ACTIVATION_AVAILABLE"] == config["PAT_RENEWAL_AVAILABLE"] == "false"
    assert config["PUBLIC_BASE_URL"] == "http://127.0.0.1:5187"
    assert component_environment(config, "worker")["AZURE_AUTH_MODE"] == "managed_identity"


def test_direct_worker_uses_shared_defaults_without_local_run_mode(native_file, monkeypatch, tmp_path):
    from backend import worker
    from backend.configuration import CONFIG_KEYS

    values = load_local_settings(ROOT, str(native_file()))
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in component_environment(values, "worker").items():
        if key in CONFIG_KEYS:
            monkeypatch.setenv(key, value)
    for key in ("AZURE_AUTH_MODE", "AZURE_SANDBOX_IDLE_SECONDS", "AZURE_SANDBOX_DISK_IMAGE_PUBLIC"):
        monkeypatch.setenv(key, "")
    monkeypatch.setattr(worker, "HEARTBEAT_PATH", tmp_path / "synthetic-worker.heartbeat")
    monkeypatch.setattr(worker, "create_engine", lambda *a, **k: object())
    monkeypatch.setattr(worker, "require_current_schema", lambda engine: None)
    monkeypatch.setattr(worker, "create_client_from_env", lambda: object())
    monkeypatch.setattr(start.sys, "argv", ["worker.py"])
    captured = []
    class SyntheticWorker:
        def __init__(self, *args, **kwargs):
            captured.append(kwargs)
        def run_once(self):
            raise KeyboardInterrupt
    monkeypatch.setattr(worker, "SandboxWorker", SyntheticWorker)
    with pytest.raises(KeyboardInterrupt):
        worker.main()
    assert captured[0]["auto_suspend_seconds"] == 1800
    assert captured[0]["disk_image_is_public"] is True
    assert worker.HEARTBEAT_PATH.is_file()
    assert "RUN_MODE" not in os.environ


@pytest.mark.parametrize("line", ["RUN_MODE=native", "UNSUPPORTED_SETTING=x"])
def test_duplicate_and_unknown_keys_are_rejected(native_file, line):
    path = native_file()
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + line)
    with pytest.raises(ConfigurationError, match="duplicate|Unsupported"):
        load_local_settings(ROOT, str(path))


def test_occupied_port_fails_without_taking_over_listener():
    with socket.socket() as owner:
        owner.bind(("127.0.0.1", 0))
        owner.listen()
        with pytest.raises(native.NativeStartError, match="unavailable"):
            native.check_port(owner.getsockname()[1])
        assert owner.fileno() >= 0


def test_migration_is_explicit_and_failure_is_redacted(native_file, monkeypatch, capsys):
    calls = []
    def fail(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=1, stdout="", stderr=kwargs["env"]["DATABASE_URL"])
    monkeypatch.setattr(native.subprocess, "run", fail)
    monkeypatch.setattr(native, "spawn", lambda *args: pytest.fail("migration must not start services"))
    with pytest.raises(native.NativeStartError, match="Explicit migration failed"):
        native.run_native(ROOT, load_local_settings(ROOT, str(native_file())), migrate=True)
    assert calls[0][0][1:] == ["-m", "alembic", "upgrade", "head"]
    assert "synthetic-db-secret" not in capsys.readouterr().out


def test_readiness_rejects_foreign_health_and_reports_child_failure(monkeypatch):
    class Response:
        status = 200
        headers = {"X-Copilot-Native-Run": "different-session"}
        def read(self):
            return b'{"status":"ok"}'
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    monkeypatch.setattr(native, "build_opener", lambda *args: SimpleNamespace(open=lambda *a, **k: Response()))
    with pytest.raises(native.NativeStartError, match="identity did not match"):
        native.wait_ready("http://127.0.0.1:1/api/health", "owned-session", [], timeout=0.01)
    dead = SimpleNamespace(poll=lambda: 3, returncode=3)
    with pytest.raises(native.NativeStartError, match="frontend exited"):
        native.wait_ready("http://127.0.0.1:1/api/health", "owned-session", [("frontend", dead)])


def test_standalone_frontend_keeps_its_command(monkeypatch):
    calls = []
    monkeypatch.setattr(start.sys, "argv", ["start.py", "frontend"])
    monkeypatch.setattr(start.subprocess, "run", lambda command, **kwargs: calls.append(command))
    assert start.main() == 0
    assert calls[0][1:] == ["--prefix", "frontend", "run", "dev", "--", "--port", "5173", "--strictPort"]


def container_config(native_file):
    return load_local_settings(ROOT, str(native_file(
        RUN_MODE="container", DATABASE_URL="mysql+pymysql://dev:synthetic-db-secret@mysql:3306/sandbox_test_native",
        MYSQL_DATABASE="sandbox_test_native", MYSQL_USER="dev", MYSQL_PASSWORD="synthetic-db-secret",
        MYSQL_ROOT_PASSWORD="synthetic-root-secret",
    )))


@pytest.mark.parametrize("migrate", [False, True])
@pytest.mark.parametrize("docker_environment", [
    {},
    {
        "DOCKER_CONTEXT": "synthetic-owned-context",
        "DOCKER_CONFIG": r"C:\synthetic\docker-config",
        "COMPOSE_PROJECT_NAME": "synthetic-context-project",
    },
    {
        "DOCKER_HOST": "tcp://127.0.0.1:2376",
        "DOCKER_TLS_VERIFY": "1",
        "DOCKER_CERT_PATH": r"C:\synthetic\docker-certs",
        "COMPOSE_PROJECT_NAME": "synthetic-host-project",
    },
], ids=["default", "context", "tls-host"])
def test_container_uses_normalized_file_config_and_only_explicit_migrations(
    native_file, monkeypatch, migrate, docker_environment,
):
    config = container_config(native_file)
    for key in list(os.environ):
        if key.startswith("DOCKER_") or key == "COMPOSE_PROJECT_NAME":
            monkeypatch.delenv(key)
    for key, value in docker_environment.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("PAT_ACTIVATION_AVAILABLE", "true")
    compose_overrides = {
        "COMPOSE_FILE": "foreign-project.yaml",
        "COMPOSE_PROFILES": "foreign-profile",
        "COMPOSE_ENV_FILES": "foreign.env",
    }
    for key, value in compose_overrides.items():
        monkeypatch.setenv(key, value)
    calls = []
    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(start.subprocess, "run", run)
    assert start.run_container(ROOT, config, migrate=migrate) == 0
    for command, options in calls:
        assert command[:4] == ["docker", "compose", "--env-file", os.devnull]
        assert options["env"]["PAT_ACTIVATION_AVAILABLE"] == "false"
        assert options["env"]["AZURE_SANDBOX_IDLE_SECONDS"] == "1800"
        for key, value in docker_environment.items():
            assert options["env"].get(key) == value
        if not docker_environment:
            assert not any(key.startswith("DOCKER_") or key == "COMPOSE_PROJECT_NAME" for key in options["env"])
        assert not compose_overrides.keys() & options["env"].keys()
        assert "RUN_MODE" not in options["env"]
    if migrate:
        assert len(calls) == 2
        assert calls[0][0][-4:] == ["up", "-d", "--wait", "mysql"]
        assert calls[1][0][-6:] == ["api", "python", "-m", "alembic", "upgrade", "head"]
    else:
        assert len(calls) == 1
        assert calls[0][0][-4:] == ["up", "-d", "--build", "--wait"]
        assert "alembic" not in calls[0][0]


@pytest.mark.parametrize("override", [
    {"DATABASE_URL": "mysql+pymysql://dev:secret@127.0.0.1:3307/sandbox_test_native"},
    {"MYSQL_PASSWORD": "different-secret"},
    {"MYSQL_ROOT_PASSWORD": ""},
])
def test_container_rejects_wrong_target_or_initialization_credentials(native_file, override):
    config = container_config(native_file)
    config.update(override)
    with pytest.raises(ConfigurationError, match="DATABASE_URL|MYSQL_ROOT_PASSWORD"):
        load_local_settings(ROOT, str(native_file(**config)))


def test_container_failure_is_explicit_and_does_not_delete_services(native_file, monkeypatch, capsys):
    calls = []
    config = container_config(native_file)
    def fail(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=1, stdout="", stderr=config["DATABASE_URL"])
    monkeypatch.setattr(start.subprocess, "run", fail)
    with pytest.raises(ConfigurationError, match="Partial services may remain"):
        start.run_container(ROOT, config)
    assert len(calls) == 1
    assert "down" not in calls[0]
    assert "synthetic-db-secret" not in capsys.readouterr().out


def test_compose_components_forward_the_shared_contract_without_forcing_pat():
    import re
    from backend.configuration import API_KEYS, WORKER_KEYS

    def forwarded_keys(path):
        return set(re.findall(r"^      ([A-Z_]+): \$\{", path.read_text(encoding="utf-8"), re.MULTILINE))
    api_keys = forwarded_keys(ROOT / "compose.shared.yaml")
    worker_keys = forwarded_keys(ROOT / "compose.worker.yaml")
    assert API_KEYS <= api_keys
    assert WORKER_KEYS <= worker_keys
    assert not {"APP_SECRET", "JWT_SECRET", "GITHUB_CLIENT_SECRET"} & worker_keys
    keepalive = (ROOT / "compose.worker.yaml").read_text(encoding="utf-8").split("\n  worker:", 1)[0]
    assert re.search(r"^      DATABASE_URL: \$\{DATABASE_URL:\?", keepalive, re.MULTILINE)
    for key in ("AZURE_AUTH_MODE", "AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET",
                "AZURE_MANAGED_IDENTITY_CLIENT_ID"):
        assert re.search(rf"^      {key}: \$\{{{key}[:-]", keepalive, re.MULTILINE)
    pat_overlay = (ROOT / "compose.pat-local.yaml").read_text(encoding="utf-8")
    assert re.search(r"PAT_ACTIVATION_AVAILABLE: \$\{PAT_ACTIVATION_AVAILABLE:-false\}", pat_overlay)


@pytest.mark.parametrize("mode,command", [
    ("native", []), ("native", ["migrate"]), ("container", []), ("container", ["migrate"]),
])
def test_launcher_dispatches_only_from_run_mode(native_file, monkeypatch, mode, command):
    config = container_config(native_file) if mode == "container" else load_local_settings(ROOT, str(native_file()))
    path = native_file(**config)
    calls = []
    def run(root, actual_config, **kwargs):
        calls.append((actual_config, kwargs))
        return 0
    monkeypatch.setattr(native, "run_native", run if mode == "native" else lambda *a, **k: pytest.fail("wrong runner"))
    monkeypatch.setattr(start, "run_container", run if mode == "container" else lambda *a, **k: pytest.fail("wrong runner"))
    monkeypatch.setattr(start.sys, "argv", ["start.py", *command, "--env-file", str(path)])
    assert start.main() == 0
    assert calls == [(config, {"migrate": bool(command)})]


def test_legacy_mode_cannot_override_file_and_pat_argument_is_removed(native_file, monkeypatch, capsys):
    path = native_file()
    monkeypatch.setattr(start.sys, "argv", ["start.py", "local-http", "--env-file", str(path)])
    with pytest.raises(SystemExit) as caught:
        start.main()
    assert caught.value.code == 1
    assert "conflicts with RUN_MODE" in capsys.readouterr().err
    monkeypatch.setattr(start.sys, "argv", ["start.py", "native", "--pat"])
    with pytest.raises(SystemExit) as caught:
        start.main()
    assert caught.value.code == 2


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required for native Vite checks")
def test_native_vite_error_log_redacts_oauth_query(tmp_path):
    env = native.base_environment()
    env.update(COPILOT_NATIVE_DEV="true", COPILOT_NATIVE_ENV_DIR=str(tmp_path))
    result = subprocess.run([
        "node", "--input-type=module", "-e",
        "import config from './vite.config.js'; "
        "config.customLogger.error('http proxy error: /api/auth/callback?code=synthetic-code&state=synthetic-state');",
    ], cwd=ROOT / "frontend", env=env, capture_output=True, text=True, check=True)
    output = result.stdout + result.stderr
    assert "synthetic-code" not in output
    assert "synthetic-state" not in output
    assert "/api/auth/callback?[redacted]" in output


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required for native Vite checks")
@pytest.mark.parametrize("pat,keepalive,failure", [
    (False, False, None), (False, True, None), (True, False, None), (False, False, "frontend"),
    (False, False, "worker"), (False, False, "worker-start"),
])
def test_owned_api_and_real_vite_proxy_start_and_clean_up(native_file, monkeypatch, capfd, pat, keepalive, failure):
    from backend import app as app_module

    application = Flask("synthetic-native-lifecycle")
    disposed = []
    application.extensions["db_engine"] = SimpleNamespace(dispose=lambda: disposed.append(True))
    application.add_url_rule("/api/health", endpoint="health", view_func=lambda: jsonify(status="ok"))
    application.add_url_rule("/api/auth/callback", endpoint="callback", view_func=lambda: ("callback", 200))
    def create_application():
        assert os.environ["APPROVAL_ONLY"] == "false"
        assert os.environ["PAT_RENEWAL_AVAILABLE"] == ("true" if pat else "false")
        assert "AZURE_CLIENT_SECRET" in os.environ
        return application
    monkeypatch.setattr(app_module, "create_app", create_application)
    ports = []
    for _ in range(2):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            ports.append(probe.getsockname()[1])
    assert len(set(ports)) == 2
    previous = os.environ.copy()
    original_sleep = native.time.sleep
    original_spawn = native.spawn
    owned = []
    def spawn_owned(command, cwd, environment):
        if command[1:3] == ["-m", "backend.worker"]:
            assert not {"APP_SECRET", "JWT_SECRET", "GITHUB_CLIENT_SECRET", "GITHUB_CLIENT_ID"} & environment.keys()
            command = [command[0], "-c",
                       "import os,time; from pathlib import Path; "
                       "Path(os.environ['WORKER_HEARTBEAT_PATH']).touch(); time.sleep(60)"]
            if failure == "worker-start":
                command = [command[0], "-c", "raise SystemExit(3)"]
        elif command[1:3] == ["-m", "backend.keepalive"]:
            assert environment["DATABASE_URL"] == config["DATABASE_URL"]
            assert environment["CONDITIONAL_KEEPALIVE_ENABLED"] == str(keepalive).lower()
            assert environment["AZURE_CLIENT_SECRET"] == config["AZURE_CLIENT_SECRET"]
            assert "APP_SECRET" not in environment
            command = [command[0], "-c", "import time; time.sleep(60)"]
        else:
            assert "AZURE_CLIENT_SECRET" not in environment
            assert "APP_SECRET" not in environment
        process = original_spawn(command, cwd, environment)
        owned.append(process)
        return process
    monkeypatch.setattr(native, "spawn", spawn_owned)
    checked = []
    def interrupt_after_ready(delay):
        if delay != 0.5:
            return original_sleep(delay)
        opener = build_opener(ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{ports[0]}/", timeout=5) as response:
            assert response.status == 200
            assert b"/src/main.jsx" in response.read()
        with opener.open(
            f"http://127.0.0.1:{ports[0]}/api/auth/callback?code=synthetic-private-code", timeout=5,
        ) as response:
            assert response.read() == b"callback"
        checked.append(True)
        if failure in ("frontend", "worker"):
            owned[0 if failure == "frontend" else 1].terminate()
            return original_sleep(delay)
        raise KeyboardInterrupt
    monkeypatch.setattr(native.time, "sleep", interrupt_after_ready)
    config = load_local_settings(ROOT, str(native_file(
        PAT_ACTIVATION_AVAILABLE=str(pat).lower(), PAT_RENEWAL_AVAILABLE=str(pat).lower(),
        CONDITIONAL_KEEPALIVE_ENABLED=str(keepalive).lower(),
        WEB_PORT=str(ports[0]), API_PORT=str(ports[1]),
    )))
    expected = native.NativeStartError if failure else KeyboardInterrupt
    with pytest.raises(expected):
        native.run_native(ROOT, config)
    assert checked == ([] if failure == "worker-start" else [True])
    assert disposed == [True]
    assert all(process.poll() is not None for process in owned)
    assert len(owned) == 3
    assert dict(os.environ) == previous
    for port in ports:
        native.check_port(port)
    logs = capfd.readouterr()
    assert ("Native portal ready" in logs.out) == (failure != "worker-start")
    assert "synthetic-private-code" not in logs.err
    assert "synthetic-oauth-secret" not in logs.out + logs.err
