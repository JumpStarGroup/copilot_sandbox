import os
import re
import ssl
import sys
from urllib.parse import unquote, urlsplit

import pymysql


DATABASE_NAME = "sandbox"
MYSQL_ADMIN_USER = "sandboxadmin"
APP_USER = "sandbox_app"
MIGRATION_USER = "sandbox_migrator"
APP_PRIVILEGES = "SELECT, INSERT, UPDATE, DELETE"
MIGRATION_PRIVILEGES = (
    "ALTER, CREATE, CREATE TEMPORARY TABLES, DELETE, DROP, INDEX, INSERT, "
    "REFERENCES, SELECT, UPDATE"
)


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"{name} is required.")
    return value


def _database_url(name: str, user: str, host: str):
    value = _required(name)
    url = urlsplit(value)
    if (
        url.scheme != "mysql+pymysql"
        or unquote(url.username or "") != user
        or (url.hostname or "").lower() != host
        or url.port not in (None, 3306)
        or url.path != f"/{DATABASE_NAME}"
        or url.query
        or url.fragment
        or not url.password
    ):
        raise ValueError(f"{name} must identify the approved MySQL user, host, and database.")
    return unquote(url.password)


def _settings() -> dict[str, object]:
    host = _required("MYSQL_HOST").lower()
    if not re.fullmatch(r"[a-z0-9-]+\.mysql\.database\.azure\.com", host):
        raise ValueError("MYSQL_HOST must be the approved Azure MySQL FQDN.")
    if _required("MYSQL_DATABASE") != DATABASE_NAME:
        raise ValueError("MYSQL_DATABASE must be sandbox.")
    admin_password = _required("MYSQL_ADMIN_PASSWORD")
    app_password = _database_url("DATABASE_URL", APP_USER, host)
    migration_password = _database_url("MIGRATION_DATABASE_URL", MIGRATION_USER, host)
    if len(admin_password) < 16:
        raise ValueError("MYSQL_ADMIN_PASSWORD does not meet the server password policy.")
    if app_password == migration_password:
        raise ValueError("The application and migration credentials must be distinct.")
    return {
        "host": host,
        "admin_password": admin_password,
        "app_password": app_password,
        "migration_password": migration_password,
    }


def _connect(host: str, user: str, password: str):
    tls = ssl.create_default_context()
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    connection = pymysql.connect(
        host=host,
        port=3306,
        user=user,
        password=password,
        database=DATABASE_NAME,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
        ssl=tls,
        autocommit=True,
    )
    with connection.cursor() as cursor:
        cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
        row = cursor.fetchone()
        if not row or not row[1]:
            connection.close()
            raise RuntimeError("The MySQL session did not negotiate TLS.")
    return connection


def _create_user(cursor, user: str, password: str, privileges: str) -> None:
    cursor.execute("CREATE USER %s@'%%' IDENTIFIED BY %s", (user, password))
    cursor.execute(f"GRANT {privileges} ON `{DATABASE_NAME}`.* TO '{user}'@'%'")


def run() -> None:
    settings = _settings()
    stage = "admin-connect"
    try:
        admin = _connect(
            settings["host"], MYSQL_ADMIN_USER, settings["admin_password"]
        )
        try:
            with admin.cursor() as cursor:
                stage = "create-accounts"
                _create_user(
                    cursor, APP_USER, settings["app_password"], APP_PRIVILEGES
                )
                _create_user(
                    cursor,
                    MIGRATION_USER,
                    settings["migration_password"],
                    MIGRATION_PRIVILEGES,
                )
        finally:
            admin.close()

        for stage, user, password in (
            ("verify-app-account", APP_USER, settings["app_password"]),
            ("verify-migration-account", MIGRATION_USER, settings["migration_password"]),
        ):
            connection = _connect(settings["host"], user, password)
            connection.close()
    except pymysql.MySQLError as exc:
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else "unknown"
        print(f"Database bootstrap failed at {stage} (MySQL error {code}).", file=sys.stderr)
        raise SystemExit(1) from None
    except RuntimeError as exc:
        print(f"Database bootstrap failed at {stage}: {exc}", file=sys.stderr)
        raise SystemExit(1) from None

    print("Database TLS verified; application and migration accounts created and verified.")


if __name__ == "__main__":
    run()
