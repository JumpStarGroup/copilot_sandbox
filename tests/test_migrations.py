import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate.api import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import MetaData, Table, create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app import create_app
from backend.database import require_current_schema
from backend.models import Base, SandboxResource, User


ROOT = Path(__file__).resolve().parent.parent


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
def test_existing_awaiting_delivery_migrates_without_changing_inflight_or_deleted_records(tmp_path, monkeypatch, database):
    if database == "mysql":
        url = os.environ.get("MYSQL_MIGRATION_TEST_DATABASE_URL")
        if not url:
            pytest.skip("Set MYSQL_MIGRATION_TEST_DATABASE_URL to an empty, dedicated MySQL test database.")
        parsed = make_url(url)
        if parsed.get_backend_name() != "mysql" or not parsed.database or not parsed.database.startswith("sandbox_test_"):
            pytest.fail("Migration tests require a dedicated sandbox_test_ MySQL database.")
        engine = create_engine(url)
        try:
            if inspect(engine).get_table_names():
                pytest.fail("Migration tests require an empty MySQL database.")
        finally:
            engine.dispose()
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
