import time
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError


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
