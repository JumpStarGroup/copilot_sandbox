"""Cloud-only entrypoints for the explicitly approved first deployment."""

import argparse
import os
import re
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

from .database import database_connect_args, require_current_schema
from .models import Base


REVISION = "0009_keepalive_rules"
HOST = "mysql-sandbox-286c0155.mysql.database.azure.com"


class ConfigurationError(ValueError):
    pass


def database_url(user: str) -> str:
    host = os.environ.get("MYSQL_HOST", HOST)
    if not re.fullmatch(r"[a-z0-9-]+\.mysql\.database\.azure\.com", host):
        raise ConfigurationError("MYSQL_HOST must be an Azure MySQL FQDN.")
    value = os.environ.get("DATABASE_URL", "")
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ConfigurationError("DATABASE_URL is not a valid MySQL URL.") from None
    if (
        url.drivername != "mysql+pymysql"
        or url.username != user
        or url.host != host
        or url.port not in (None, 3306)
        or url.database != "sandbox"
        or not url.password
        or url.query
    ):
        raise ConfigurationError(f"DATABASE_URL must target {user} on the approved sandbox database.")
    if os.environ.get("DATABASE_TLS_REQUIRED") != "true":
        raise ConfigurationError("DATABASE_TLS_REQUIRED must be true.")
    return value


def migrate() -> None:
    url = database_url("sandbox_migrator")
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    if ScriptDirectory.from_config(config).get_heads() != [REVISION]:
        raise ConfigurationError("The first-deployment migration revision changed; review the candidate.")
    engine = create_engine(url, hide_parameters=True, connect_args=database_connect_args(url))
    try:
        with engine.connect() as connection:
            schema = inspect(connection)
            if schema.get_table_names() or schema.get_view_names():
                raise ConfigurationError("The database is not empty; do not rerun first migration.")
        command.upgrade(config, REVISION)
        require_current_schema(engine, attempts=1)
        with engine.connect() as connection:
            actual = set(inspect(connection).get_table_names())
            expected = set(Base.metadata.tables) | {"alembic_version"}
            if actual != expected:
                raise ConfigurationError("The migrated table set does not match the candidate.")
    finally:
        engine.dispose()
    print(f"First database migration succeeded at revision {REVISION}.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("migrate", "api", "worker"))
    action = parser.parse_args().action
    try:
        if action == "migrate":
            migrate()
            return
        database_url("sandbox_app")
        if action == "api":
            app_secret = os.environ.get("APP_SECRET", "")
            jwt_secret = os.environ.get("JWT_SECRET", "")
            if len(app_secret) < 32 or len(jwt_secret) < 32 or app_secret == jwt_secret:
                raise ConfigurationError("APP_SECRET and JWT_SECRET must be distinct, at least 32 characters each.")
    except ConfigurationError as error:
        raise SystemExit(f"First deployment configuration rejected: {error}") from None
    except SQLAlchemyError as error:
        original = getattr(error, "orig", None)
        args = getattr(original, "args", ())
        code = args[0] if args and isinstance(args[0], int) else "unknown"
        raise SystemExit(
            f"First migration failed ({type(error).__name__}, MySQL code {code}); inspect state, do not rerun."
        ) from None
    if action == "api":
        os.execvp("gunicorn", [
            "gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "backend.app:create_app()",
        ])
    os.execv(sys.executable, [sys.executable, "-m", "backend.worker"])


if __name__ == "__main__":
    main()
