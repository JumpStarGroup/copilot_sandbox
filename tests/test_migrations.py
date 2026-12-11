import os
import ssl
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate.api import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import MetaData, Table, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend import cloud_release
from backend.app import create_app
from backend.database import database_connect_args, require_current_schema
from backend.models import (
    Base, SandboxConditionalKeepalive, SandboxKeepaliveAttempt, SandboxKeepaliveRules, SandboxRequest,
    SandboxResource, User, WechatBinding, WechatInstance, WechatLoginAttempt,
)


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def database_tls_env(monkeypatch):
    monkeypatch.delenv("DATABASE_TLS_CA_FILE", raising=False)
    monkeypatch.delenv("DATABASE_TLS_REQUIRED", raising=False)


def test_required_database_tls_checks_certificates_and_preserves_local_mode(monkeypatch, database_tls_env):
    assert database_connect_args("sqlite://") == {}
    assert database_connect_args("mysql+pymysql://user:password@localhost/sandbox") == {}
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "true")
    options = database_connect_args("mysql+pymysql://user:password@mysql.example.test/sandbox")
    context = options["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert (options["connect_timeout"], options["read_timeout"], options["write_timeout"]) == (5, 10, 10)


@pytest.mark.parametrize("url", [
    "sqlite://",
    "mysql://user:password@mysql.example.test/sandbox",
    "mysql+pymysql://user:password@mysql.example.test/sandbox?ssl_disabled=true",
    "mysql+pymysql://user:password@mysql.example.test/sandbox?ssl_verify_identity=false",
])
def test_required_database_tls_rejects_other_drivers_and_url_overrides(monkeypatch, database_tls_env, url):
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "true")
    with pytest.raises(RuntimeError, match="database TLS"):
        database_connect_args(url)


def test_database_tls_configuration_fails_explicitly(monkeypatch, tmp_path, database_tls_env):
    url = "mysql+pymysql://user:password@mysql.example.test/sandbox"
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "typo")
    with pytest.raises(RuntimeError, match="must be true or false"):
        database_connect_args(url)
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "false")
    monkeypatch.setenv("DATABASE_TLS_CA_FILE", str(tmp_path / "missing-ca.pem"))
    with pytest.raises(RuntimeError, match="requires DATABASE_TLS_REQUIRED=true"):
        database_connect_args(url)
    monkeypatch.setenv("DATABASE_TLS_REQUIRED", "true")
    with pytest.raises(RuntimeError, match="trust store could not be loaded"):
        database_connect_args(url)


def test_initial_migration_matches_models_and_accepts_records(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    engine = create_engine(url)
    require_current_schema(engine, attempts=1)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with Session(engine) as session:
        session.add(User(github_id=123, login="example"))
        session.commit()
        assert session.query(User).filter_by(github_id=123).one().login == "example"
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "a" * 40,
        "JWT_SECRET": "b" * 40,
        "DATABASE_URL": url,
        "GITHUB_CLIENT_ID": "client",
        "GITHUB_CLIENT_SECRET": "secret",
        "PUBLIC_BASE_URL": "http://localhost:8080",
        "COOKIE_SECURE": False,
        "ADMIN_GITHUB_LOGINS": "migration-test-reviewer",
    })
    assert app.test_client().get("/api/health").status_code == 200
    app.extensions["db_engine"].dispose()
    engine.dispose()


def test_unmigrated_database_is_not_accepted(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'unmigrated.db'}")
    with pytest.raises(RuntimeError, match="schema is not current"):
        require_current_schema(engine, attempts=1)
    engine.dispose()


@pytest.mark.parametrize("database", ("sqlite", "mysql"))
def test_keepalive_rules_upgrade_preserves_old_decisions_and_intervals(tmp_path, monkeypatch, database):
    url = (mysql_migration_url("MYSQL_KEEPALIVE_MIGRATION_TEST_DATABASE_URL") if database == "mysql"
           else f"sqlite:///{tmp_path / 'keepalive-upgrade.db'}")
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0008_conditional_keepalive")
    engine = create_engine(url)
    previous = Table("sandbox_keepalive_attempts", MetaData(), autoload_with=engine)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with Session(engine) as session, session.begin():
        owner = User(github_id=987, login="owner")
        session.add(owner)
        session.flush()
        request = SandboxRequest(user_id=owner.id, status="approved", purpose="test", sandbox_type="copilot")
        session.add(request)
        session.flush()
        resource = SandboxResource(id="old-resource", request_id=request.id, owner_user_id=owner.id,
                                   environment_name="old-env", azure_sandbox_id="old-azure")
        session.add(resource)
        session.flush()
        session.add(SandboxConditionalKeepalive(resource_id=resource.id, interval_seconds=300,
                                               configured_at=now, enabled_at=now, next_check_at=now))
        session.execute(previous.insert().values(
            id="old-attempt", cycle_id="old-cycle", resource_id=resource.id, sandbox_id_snapshot="old-azure",
            created_at=now, recorded_at=now, window_start_at=now, window_end_at=now, interval_seconds=300,
            status="succeeded", matched_host="telemetry.enterprise.githubcopilot.com", decision_type="denied",
        ))
    command.upgrade(config, "head")
    with Session(engine) as session:
        rules = session.get(SandboxKeepaliveRules, 1)
        assert rules.version == 1 and [(rule["host"], rule["enabled"]) for rule in rules.rules] == [
            ("api.enterprise.githubcopilot.com", True), ("api.business.githubcopilot.com", True),
            ("telemetry.enterprise.githubcopilot.com", False), ("telemetry.business.githubcopilot.com", False),
        ]
        old = session.get(SandboxKeepaliveAttempt, "old-attempt")
        assert (old.matched_host, old.decision_type, old.rule_version, old.recorded_at) == (
            "telemetry.enterprise.githubcopilot.com", "denied", None, now.replace(tzinfo=None),
        )
        assert session.get(SandboxConditionalKeepalive, "old-resource").interval_seconds == 300
    with pytest.raises(RuntimeError, match="Keepalive rule history must be retained"):
        command.downgrade(config, "0008_conditional_keepalive")
    engine.dispose()


@pytest.mark.parametrize("database", ("sqlite", "mysql"))
def test_wechat_migration_uses_general_initialization_evidence_and_guards_reservations(tmp_path, monkeypatch, database):
    url = (mysql_migration_url("MYSQL_WECHAT_TEST_DATABASE_URL") if database == "mysql"
           else f"sqlite:///{tmp_path / 'wechat-migration.db'}")
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0005_pat_renewal")
    engine = create_engine(url)
    metadata = MetaData()
    users = Table("users", metadata, autoload_with=engine)
    requests = Table("sandbox_requests", metadata, autoload_with=engine)
    resources = Table("sandbox_resources", metadata, autoload_with=engine)
    events = Table("audit_events", metadata, autoload_with=engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(users.insert().values(
            id=1, github_id=987, login="owner", session_version=0, copilot_auth_status="not_verified",
            created_at=now, updated_at=now,
        ))
        for index in range(1, 5):
            connection.execute(requests.insert().values(
                id=index, user_id=1, sandbox_type="vscode" if index == 3 else "copilot",
                purpose="synthetic", status="approved", environment_name=f"wechat-{index}",
                created_at=now, updated_at=now,
            ))
            connection.execute(resources.insert().values(
                id=f"wechat-{index}", request_id=index, owner_user_id=1, environment_name=f"wechat-{index}",
                provisioning_status="completed", lifecycle_status="stopped", readiness_status="not_checked",
                attempt_count=0, device_auth_status="legacy", pat_update_status="not_started",
                pat_verification_status="not_run", azure_sandbox_id=f"azure-{index}" if index != 4 else None,
                created_at=now, updated_at=now,
            ))
            if index != 2:
                connection.execute(events.insert().values(
                    target_type="resource", target_id=f"wechat-{index}",
                    action="host_initialization_finished", reason="", created_at=now,
                ))
    command.upgrade(config, "0006_wechat_acp")
    instances = Table("wechat_instances", metadata, autoload_with=engine)
    bindings = Table("wechat_bindings", metadata, autoload_with=engine)
    with engine.begin() as connection:
        connection.execute(instances.insert().values(
            id="retained", resource_id="wechat-1", azure_sandbox_id="azure-1", created_by=1,
            instance_name="Reserved", name_key="reserved", runtime_instance="wc" + "1" * 32,
            create_key="synthetic-key", request_digest="1" * 64, remote_operation_id="synthetic-operation",
            onboarding_deadline=now, stage="start_dispatched", task_generation=0, attempt_count=0,
            login_status="waiting", process_status="not_observed", qr_generation=1,
            outcome_status="accepted", runtime_release_id="wechat-v1-synthetic",
            qr_ciphertext="old-encrypted-data", qr_valid_until=now, created_at=now, updated_at=now,
        ))
        connection.execute(bindings.insert().values(
            id="retained", resource_id="wechat-1", instance_id="retained", slot=1, created_at=now,
        ))
    with pytest.raises(RuntimeError, match="Drain or reconcile"):
        command.upgrade(config, "0007_wechat_attempts")
    assert "current_attempt_id" not in {c["name"] for c in inspect(engine).get_columns("wechat_instances")}
    confirmed = now.replace(microsecond=0)
    with engine.begin() as connection:
        connection.execute(instances.update().values(
            stage="login_confirmed", login_status="confirmed", login_confirmed_at=confirmed,
        ))
    command.upgrade(config, "0007_wechat_attempts")
    with Session(engine) as session:
        for index in range(1, 5):
            resource = session.get(SandboxResource, f"wechat-{index}")
            assert (resource.copilot_initialized_at is not None) is (index == 1)
            assert resource.lifecycle_status == "stopped" and resource.pat_activated_at is None
        item = session.get(WechatInstance, "retained")
        assert item.current_attempt_id is None and item.qr_ciphertext is None and item.qr_valid_until is None
        assert item.login_confirmed_at == confirmed.replace(tzinfo=None) and item.stage == "login_confirmed"
        assert item.remote_operation_id == "synthetic-operation" and item.runtime_release_id == "wechat-v1-synthetic"
        assert session.get(WechatBinding, "retained").slot == 1
        session.add(WechatLoginAttempt(id="candidate", instance_id=item.id, release_id="wechat-v2-synthetic",
                                      stage="queued", onboarding_deadline=now, created_at=now))
        session.commit()
    with pytest.raises(RuntimeError, match="login attempts exist"):
        command.downgrade(config, "0006_wechat_acp")
    with Session(engine) as session:
        session.delete(session.get(WechatLoginAttempt, "candidate"))
        session.commit()
    with pytest.raises(RuntimeError, match="reservations exist"):
        command.downgrade(config, "0005_pat_renewal")
    with engine.connect() as connection:
        assert connection.scalar(resources.select().with_only_columns(resources.c.id).where(resources.c.id == "wechat-1"))
        assert "wechat_instances" in inspect(connection).get_table_names()
    engine.dispose()


def mysql_migration_url(variable):
    url = os.environ.get(variable)
    if not url:
        pytest.skip(f"Set {variable} to an empty, dedicated MySQL test database.")
    parsed = make_url(url)
    if parsed.get_backend_name() != "mysql" or not parsed.database or not parsed.database.startswith("sandbox_test_"):
        pytest.fail("Migration tests require a dedicated sandbox_test_ MySQL database.")
    engine = create_engine(parsed, hide_parameters=True)
    try:
        if inspect(engine).get_table_names():
            pytest.fail("Migration tests require an empty MySQL database.")
    finally:
        engine.dispose()
    return url


def test_aca_incremental_migration_honors_real_mysql_lock(monkeypatch):
    from backend.aca_release_gate import admit, finish

    url = mysql_migration_url("MYSQL_ACA_RELEASE_TEST_DATABASE_URL")
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0004_pat_credential")
    engine = create_engine(url)
    lock = "copilot-sandbox:sandbox:schema-release"
    owner = "42:" + "a" * 40
    expected = "0004_pat_credential"
    try:
        with engine.begin() as bootstrap:
            for statement in (ROOT / "infra" / "aca-release-gate.sql").read_text().split(";"):
                if statement.strip():
                    bootstrap.exec_driver_sql(statement)
        admitted = admit(engine, "keepalive")
        assert admitted
        with engine.connect() as release, engine.connect() as holder:
            assert cloud_release.migrate(release, config, "inspect", "", owner)["result"] == "migration_pending"
            assert cloud_release.migrate(release, config, "drain", expected, owner)["gate"] == "draining"
            assert admit(engine, "api") is None
            assert admit(engine, "keepalive") is None
            assert cloud_release.migrate(release, config, "fence", expected, owner)["result"] == "busy"
            release.rollback()
            finish(engine, admitted)
            assert cloud_release.migrate(release, config, "fence", expected, owner)["gate"] == "fenced"
            assert admit(engine, "worker") is None
            assert holder.scalar(text("SELECT GET_LOCK(:name, 0)"), {"name": lock}) == 1
            with pytest.raises(cloud_release.ReleaseMigrationError, match="schema_lock_unavailable"):
                cloud_release.migrate(release, config, "upgrade", expected, owner)
            assert holder.scalar(text("SELECT RELEASE_LOCK(:name)"), {"name": lock}) == 1
            assert cloud_release.migrate(release, config, "upgrade", expected, owner)["result"] == "migrated"
            result = cloud_release.migrate(release, config, "inspect", "", owner)
            assert result["result"] == "schema_current"
            assert release.scalar(text("SELECT CONNECTION_ID()")) == holder.scalar(
                text("SELECT IS_USED_LOCK(:name)"), {"name": lock},
            )
            assert cloud_release.migrate(release, config, "reopen", result["target"], owner)["gate"] == "open"
    finally:
        engine.dispose()


@pytest.mark.parametrize("database", ("sqlite", "mysql"))
def test_pat_renewal_migration_backfills_only_successful_pat_hosts(tmp_path, monkeypatch, database):
    url = (
        mysql_migration_url("MYSQL_PAT_RENEWAL_TEST_DATABASE_URL")
        if database == "mysql" else f"sqlite:///{tmp_path / 'renewal-migration.db'}"
    )
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0004_pat_credential")
    engine = create_engine(url)
    metadata = MetaData()
    users = Table("users", metadata, autoload_with=engine)
    requests = Table("sandbox_requests", metadata, autoload_with=engine)
    resources = Table("sandbox_resources", metadata, autoload_with=engine)
    events = Table("audit_events", metadata, autoload_with=engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(users.insert().values(
            id=1, github_id=987, login="owner", session_version=0, copilot_auth_status="not_verified",
            created_at=now, updated_at=now,
        ))
        for index in range(1, 5):
            connection.execute(requests.insert().values(
                id=index, user_id=1, sandbox_type="copilot", purpose="build", status="approved",
                environment_name=f"renewal-{index}", created_at=now, updated_at=now,
            ))
            connection.execute(resources.insert().values(
                id=f"renewal-{index}", request_id=index, owner_user_id=1, environment_name=f"renewal-{index}",
                provisioning_status="completed" if index != 2 else "initializing",
                lifecycle_status="stopped", readiness_status="not_checked", attempt_count=0,
                device_auth_status="pat_ready" if index != 3 else "legacy",
                pat_credential_name=None if index == 3 else f"credential-{index}",
                azure_sandbox_id=f"azure-{index}" if index != 4 else None,
                created_at=now, updated_at=now,
            ))
            if index != 2:
                connection.execute(events.insert().values(
                    target_type="resource", target_id=f"renewal-{index}",
                    action="host_initialization_finished", reason="", created_at=now,
                ))
    command.upgrade(config, "head")
    with Session(engine) as db:
        for index in range(1, 5):
            resource = db.get(SandboxResource, f"renewal-{index}")
            assert (resource.pat_activated_at is not None) is (index == 1)
            assert resource.pat_update_status == "not_started" and resource.pat_verification_status == "not_run"
            assert resource.lifecycle_status == "stopped"
    engine.dispose()


@pytest.mark.parametrize("database", ("sqlite", "mysql"))
def test_existing_awaiting_delivery_migrates_without_changing_inflight_or_deleted_records(tmp_path, monkeypatch, database):
    if database == "mysql":
        url = mysql_migration_url("MYSQL_MIGRATION_TEST_DATABASE_URL")
    else:
        url = f"sqlite:///{tmp_path / 'old.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0002_create_reconciliation")
    engine = create_engine(url)
    metadata = MetaData()
    users = Table("users", metadata, autoload_with=engine)
    requests = Table("sandbox_requests", metadata, autoload_with=engine)
    resources = Table("sandbox_resources", metadata, autoload_with=engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(users.insert().values(
            id=1, github_id=123, login="owner", session_version=0, copilot_auth_status="not_verified",
            created_at=now, updated_at=now,
        ))
        for index, state in enumerate(("unknown", "unknown", "deleted", "running"), 1):
            connection.execute(requests.insert().values(
                id=index, user_id=1, sandbox_type="copilot", purpose="build", status="approved",
                environment_name=f"env-{index}", created_at=now, updated_at=now,
            ))
            connection.execute(resources.insert().values(
                id=f"resource-{index}", request_id=index, owner_user_id=1, environment_name=f"env-{index}",
                provisioning_status="awaiting_delivery", lifecycle_status=state,
                readiness_status="not_checked", operation_type="create" if index == 2 else None,
                operation_stage="create_in_flight" if index == 2 else None,
                operation_id="uncertain-create" if index == 2 else None,
                azure_sandbox_id="existing-sandbox" if index == 4 else None,
                attempt_count=0, created_at=now, updated_at=now,
            ))
    command.upgrade(config, "head")
    with Session(engine) as session:
        migrated = session.get(SandboxResource, "resource-1")
        inflight = session.get(SandboxResource, "resource-2")
        deleted = session.get(SandboxResource, "resource-3")
        existing = session.get(SandboxResource, "resource-4")
        assert migrated is not None and migrated.provisioning_status == "awaiting_activation"
        assert migrated.device_auth_status == "not_started" and migrated.operation_type is None
        assert inflight is not None and inflight.provisioning_status == "awaiting_delivery"
        assert inflight.device_auth_status == "legacy" and inflight.operation_id == "uncertain-create"
        assert deleted is not None and deleted.lifecycle_status == "deleted"
        assert deleted.device_auth_status == "legacy"
        assert existing is not None and existing.azure_sandbox_id == "existing-sandbox"
        assert existing.provisioning_status == "awaiting_delivery" and existing.device_auth_status == "legacy"
    engine.dispose()
