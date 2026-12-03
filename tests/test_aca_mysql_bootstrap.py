import importlib.util
from pathlib import Path

import pytest
import pymysql


MODULE_PATH = Path(__file__).resolve().parents[1] / "infra" / "mysql-bootstrap" / "bootstrap.py"
SPEC = importlib.util.spec_from_file_location("mysql_bootstrap", MODULE_PATH)
bootstrap = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(bootstrap)


def configure(monkeypatch, *, host="mysql-example.mysql.database.azure.com"):
    monkeypatch.setenv("MYSQL_HOST", host)
    monkeypatch.setenv("MYSQL_DATABASE", "sandbox")
    monkeypatch.setenv("MYSQL_ADMIN_PASSWORD", "admin-secret-not-logged")
    monkeypatch.setenv(
        "DATABASE_URL",
        f"mysql+pymysql://sandbox_app:app-secret@{host}:3306/sandbox",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        f"mysql+pymysql://sandbox_migrator:migration-secret@{host}:3306/sandbox",
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MYSQL_HOST", "127.0.0.1"),
        ("MYSQL_DATABASE", "other"),
        ("DATABASE_URL", "mysql+pymysql://wrong:secret@mysql-example.mysql.database.azure.com/sandbox"),
        ("MIGRATION_DATABASE_URL", "mysql+pymysql://sandbox_migrator:secret@other.mysql.database.azure.com/sandbox"),
    ],
)
def test_rejects_unapproved_database_targets(monkeypatch, name, value):
    configure(monkeypatch)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        bootstrap._settings()


def test_rejects_same_password_for_application_and_migration(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "mysql+pymysql://sandbox_migrator:app-secret@mysql-example.mysql.database.azure.com/sandbox",
    )
    with pytest.raises(ValueError, match="must be distinct"):
        bootstrap._settings()


def test_rejects_database_url_ssl_overrides(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv(
        "DATABASE_URL",
        "mysql+pymysql://sandbox_app:secret@mysql-example.mysql.database.azure.com/sandbox?ssl=false",
    )
    with pytest.raises(ValueError):
        bootstrap._settings()


def test_creates_only_schema_scoped_least_privilege_accounts(monkeypatch):
    configure(monkeypatch)
    statements = []

    class Cursor:
        def execute(self, query, params=None):
            statements.append((query, params))

    bootstrap._create_user(Cursor(), "sandbox_app", "secret", bootstrap.APP_PRIVILEGES)
    bootstrap._create_user(
        Cursor(), "sandbox_migrator", "other-secret", bootstrap.MIGRATION_PRIVILEGES
    )

    assert statements == [
        ("CREATE USER %s@'%%' IDENTIFIED BY %s", ("sandbox_app", "secret")),
        (
            "GRANT SELECT, INSERT, UPDATE, DELETE ON `sandbox`.* TO 'sandbox_app'@'%'",
            None,
        ),
        ("CREATE USER %s@'%%' IDENTIFIED BY %s", ("sandbox_migrator", "other-secret")),
        (
            "GRANT ALTER, CREATE, CREATE TEMPORARY TABLES, DELETE, DROP, INDEX, INSERT, REFERENCES, SELECT, UPDATE ON `sandbox`.* TO 'sandbox_migrator'@'%'",
            None,
        ),
    ]


def test_database_connection_requires_verified_tls(monkeypatch):
    observed = {}

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query):
            observed["query"] = query

        def fetchone(self):
            return ("Ssl_cipher", "TLS_AES_256_GCM_SHA384")

    class Connection:
        def cursor(self):
            return Cursor()

        def close(self):
            observed["closed"] = True

    def connect(**kwargs):
        observed.update(kwargs)
        return Connection()

    monkeypatch.setattr(bootstrap.pymysql, "connect", connect)
    connection = bootstrap._connect(
        "mysql-example.mysql.database.azure.com", "sandbox_app", "secret"
    )

    assert connection is not None
    context = observed["ssl"]
    assert context.check_hostname
    assert context.verify_mode.name == "CERT_REQUIRED"
    assert context.minimum_version == bootstrap.ssl.TLSVersion.TLSv1_2
    assert observed["connect_timeout"] == 5


def test_database_errors_do_not_echo_secret_values(monkeypatch, capsys):
    configure(monkeypatch)

    def fail_connect(*_args, **_kwargs):
        raise pymysql.OperationalError(1045, "rejected supplied secret")

    monkeypatch.setattr(bootstrap, "_connect", fail_connect)
    with pytest.raises(SystemExit) as exc:
        bootstrap.run()

    output = capsys.readouterr()
    assert exc.value.code == 1
    assert "rejected supplied secret" not in output.out + output.err
    assert "admin-secret-not-logged" not in output.out + output.err
