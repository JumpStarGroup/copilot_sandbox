import os
import ssl
import time
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError


def database_connect_args(database_url: str) -> dict[str, object]:
    required = os.environ.get("DATABASE_TLS_REQUIRED", "false").lower()
    if required not in ("true", "false"):
        raise RuntimeError("DATABASE_TLS_REQUIRED must be true or false.")
    ca_file = os.environ.get("DATABASE_TLS_CA_FILE") or None
    if required == "false":
        if ca_file:
            raise RuntimeError("DATABASE_TLS_CA_FILE requires DATABASE_TLS_REQUIRED=true.")
        return {}
    url = make_url(database_url)
    if url.drivername != "mysql+pymysql":
        raise RuntimeError("Required database TLS supports only mysql+pymysql.")
    if any(name.lower().startswith("ssl") for name in url.query):
        raise RuntimeError("Configure database TLS with DATABASE_TLS settings, not URL query options.")
    try:
        context = ssl.create_default_context(cafile=ca_file)
    except (OSError, ssl.SSLError):
        raise RuntimeError("The database TLS trust store could not be loaded.") from None
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return {
        "ssl": context,
        "connect_timeout": 5,
        "read_timeout": 10,
        "write_timeout": 10,
    }


def require_current_schema(engine: Engine, *, attempts: int = 5) -> None:
    if attempts < 1:
        raise ValueError("Database connection attempts must be positive.")
    root = Path(__file__).resolve().parent.parent
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    expected = set(ScriptDirectory.from_config(config).get_heads())
    if not expected:
        raise RuntimeError("Database migration scripts have no current revision.")
    actual: set[str] = set()
    for attempt in range(attempts):
        try:
            with engine.connect() as connection:
                actual = set(MigrationContext.configure(connection).get_current_heads())
            break
        except SQLAlchemyError:
            if attempt == attempts - 1:
                raise RuntimeError("Database connection failed after bounded retries.") from None
            time.sleep(min(2 ** attempt, 4))
    if actual != expected:
        raise RuntimeError("Database schema is not current; run the explicit database migrations.")
