"""Private ACA Job entry point for upgrading an already initialized database."""

import argparse
import json
import os
import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Connection, bindparam, create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from .aca_release_gate import GateError, change, inflight, read_gate, validate_tables
from .cloud_first import ConfigurationError, database_url
from .database import database_connect_args
from .keepalive_rules import read_rules
from .wechat_service import ACTIVE_STAGES


class ReleaseMigrationError(RuntimeError):
    pass


LEGACY_SOURCE = "0004_pat_credential"
LEGACY_TARGET = "0009_keepalive_rules"
LEGACY_TABLES = ("alembic_version", "users", "sandbox_requests", "sandbox_resources", "audit_events")


def legacy_shape(connection: Connection) -> dict:
    schema = inspect(connection)
    result = {}
    for table in LEGACY_TABLES:
        columns = {}
        for column in schema.get_columns(table):
            generic = column["type"].as_generic()
            columns[column["name"]] = (
                type(generic).__name__, getattr(generic, "length", None), column["nullable"],
            )
        result[table] = (
            columns,
            tuple(schema.get_pk_constraint(table)["constrained_columns"]),
            {tuple(item["column_names"]) for item in schema.get_unique_constraints(table)},
            {(tuple(item["constrained_columns"]), item["referred_table"], tuple(item["referred_columns"]))
             for item in schema.get_foreign_keys(table)},
            {(item["name"], tuple(item["column_names"])) for item in schema.get_indexes(table)},
        )
    return result


def legacy_preflight(connection: Connection, config: Config) -> dict[str, str]:
    source, target = schema_path(connection, ScriptDirectory.from_config(config))
    if (source, target) != (LEGACY_SOURCE, LEGACY_TARGET):
        raise ReleaseMigrationError("legacy_schema_revision_mismatch")
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    views = set(inspector.get_view_names())
    objects = tables | views
    if objects & {"aca_release_gate", "aca_release_inflight"}:
        raise ReleaseMigrationError("legacy_gate_already_present")
    if views & {"wechat_instances", "wechat_bindings", "wechat_login_attempts", "sandbox_conditional_keepalives",
                "sandbox_keepalive_attempts", "sandbox_keepalive_rules"}:
        raise ReleaseMigrationError("legacy_later_schema_present")
    if not set(LEGACY_TABLES) <= tables:
        raise ReleaseMigrationError("legacy_schema_incomplete")
    if connection.dialect.name == "mysql":
        engines = dict(connection.execute(text(
            "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
            "AND TABLE_NAME IN :tables"
        ).bindparams(bindparam("tables", LEGACY_TABLES, expanding=True))).all())
        if engines != dict.fromkeys(LEGACY_TABLES, "InnoDB"):
            raise ReleaseMigrationError("legacy_schema_requires_innodb")

    root = Path(__file__).resolve().parents[1]
    reference = Config(str(root / "alembic.ini"))
    reference.set_main_option("script_location", str(root / "migrations"))
    reference_engine = create_engine("sqlite://", poolclass=NullPool)
    try:
        with reference_engine.connect() as reference_connection:
            reference.attributes["connection"] = reference_connection
            command.upgrade(reference, LEGACY_SOURCE)
            expected = legacy_shape(reference_connection)
    finally:
        reference_engine.dispose()
    actual = legacy_shape(connection)
    for table in LEGACY_TABLES:
        columns, primary, unique, foreign, indexes = actual[table]
        exp_columns, exp_primary, exp_unique, exp_foreign, exp_indexes = expected[table]
        if (columns != exp_columns or primary != exp_primary or not exp_unique <= unique
                or not exp_foreign <= foreign or not exp_indexes <= indexes):
            raise ReleaseMigrationError("legacy_schema_structure_mismatch")
    if not idle(connection):
        raise ReleaseMigrationError("legacy_work_busy")
    return {"source": source, "target": target, "result": "legacy_snapshot_unfenced"}


def schema_path(connection: Connection, scripts: ScriptDirectory) -> tuple[str, str]:
    heads = scripts.get_heads()
    current = MigrationContext.configure(connection).get_current_heads()
    if len(heads) != 1 or len(current) != 1:
        raise ReleaseMigrationError("invalid_schema_heads")
    source, target = current[0], heads[0]
    try:
        revision = scripts.get_revision(source)
        if revision is None or revision.revision != source:
            raise ReleaseMigrationError("unrecognized_schema")
        tuple(scripts.iterate_revisions(target, source))
        ancestry = {item.revision for item in scripts.iterate_revisions(source, "base")}
    except CommandError:
        raise ReleaseMigrationError("unrecognized_schema") from None
    tables = set(inspect(connection).get_table_names())
    if (not {"users", "sandbox_requests", "sandbox_resources", "audit_events"} <= tables
            or any((table in tables) != (revision in ancestry) for table, revision in {
                "wechat_instances": "0006_wechat_acp", "wechat_bindings": "0006_wechat_acp",
                "wechat_login_attempts": "0007_wechat_attempts",
            }.items())):
        raise ReleaseMigrationError("schema_tables_do_not_match_revision")
    inspector = inspect(connection)
    rules = "0009_keepalive_rules" in ancestry
    schedules = "0008_conditional_keepalive" in ancestry
    for table, active, key, required, indexes in (
        ("sandbox_conditional_keepalives", schedules, "resource_id",
         {"lease_owner", "lease_expires_at", "status", "last_matched_host", "next_check_at",
          "generation", "interval_seconds"}, {"ix_keepalive_due"}),
        ("sandbox_keepalive_attempts", schedules, "id",
         {"cycle_id", "resource_id", "created_at", "recorded_at", "status", "request_started_at",
          "finished_at", "matched_host", "rule_version"} if rules else
         {"cycle_id", "resource_id", "created_at", "recorded_at", "status", "request_started_at",
          "finished_at", "matched_host"}, {"ix_keepalive_attempts_time", "ix_keepalive_attempts_resource_time"}),
        ("sandbox_keepalive_rules", rules, "id", {"version", "rules", "updated_at"}, set()),
    ):
        if (table in tables) != active:
            raise ReleaseMigrationError("keepalive_schema_mismatch")
        if active:
            columns = {col["name"]: col["type"] for col in inspector.get_columns(table)}
            host_col = {"sandbox_conditional_keepalives": "last_matched_host",
                        "sandbox_keepalive_attempts": "matched_host"}.get(table)
            if (not required <= columns.keys() or inspector.get_pk_constraint(table)["constrained_columns"] != [key]
                    or not indexes <= {index["name"] for index in inspector.get_indexes(table)}
                    or host_col and getattr(columns[host_col], "length", None) != (253 if rules else 100)
                    or table == "sandbox_keepalive_attempts" and ("rule_version" in columns) != rules):
                raise ReleaseMigrationError("keepalive_schema_mismatch")
    if rules:
        read_rules(connection)
    return source, target


def idle(connection: Connection) -> bool:
    if connection.scalar(text(
        "SELECT EXISTS(SELECT 1 FROM sandbox_resources WHERE operation_type IS NOT NULL "
        "OR lease_owner IS NOT NULL OR lease_expires_at IS NOT NULL "
        "OR provisioning_status = 'needs_reconciliation' OR operation_stage = 'reconciliation_required')"
    )):
        return False
    if inspect(connection).has_table("wechat_instances") and connection.scalar(text(
        "SELECT EXISTS(SELECT 1 FROM wechat_instances WHERE (stage IN :active OR stage = 'outcome_unknown') "
        "OR resource_step_operation_id IS NOT NULL OR lease_owner IS NOT NULL OR lease_expires_at IS NOT NULL)"
    ).bindparams(bindparam("active", ACTIVE_STAGES, expanding=True))):
        return False
    if inspect(connection).has_table("sandbox_conditional_keepalives"):
        return not connection.scalar(text(
            "SELECT EXISTS(SELECT 1 FROM sandbox_conditional_keepalives "
            "WHERE lease_owner IS NOT NULL OR lease_expires_at IS NOT NULL UNION ALL "
            "SELECT 1 FROM sandbox_keepalive_attempts a WHERE a.status IN ('prepared', 'dispatching') "
            "OR (a.status = 'unknown' AND NOT EXISTS (SELECT 1 FROM aca_release_inflight i "
            "WHERE i.id = a.id AND i.kind = 'keepalive_reconciled' AND i.component = 'keepalive')))"
        ))
    return True


def bootstrap_gate(connection: Connection, config: Config, owner: str) -> dict[str, str]:
    if connection.dialect.name != "mysql":
        raise ReleaseMigrationError("bootstrap_requires_mysql")
    if connection.scalar(text("SELECT GET_LOCK(:name, 0)"), {"name": "copilot-sandbox:sandbox:schema-release"}) != 1:
        raise ReleaseMigrationError("schema_lock_unavailable")
    connection.commit()
    snapshot = legacy_preflight(connection, config)
    statements = (Path(__file__).resolve().parents[1] / "infra" / "aca-release-gate.sql").read_text(
        encoding="utf-8").split(";")
    for statement in statements:
        if statement.strip():
            connection.execute(text(statement))
    connection.commit()
    migrate(connection, config, "drain", LEGACY_SOURCE, owner)
    result = migrate(connection, config, "fence", LEGACY_SOURCE, owner)
    if result["result"] != "fenced":
        raise ReleaseMigrationError("bootstrap_fence_not_confirmed")
    return {"source": snapshot["source"], "target": snapshot["target"],
            "gate": "fenced", "result": "bootstrap_fenced"}


def migrate(connection: Connection, config: Config, action: str, expected: str, owner: str) -> dict[str, str]:
    if action in ("preflight", "bootstrap"):
        if expected:
            raise ReleaseMigrationError("legacy_preflight_expected_not_allowed")
        return legacy_preflight(connection, config) if action == "preflight" else bootstrap_gate(connection, config, owner)
    scripts = ScriptDirectory.from_config(config)
    source, target = schema_path(connection, scripts)
    validate_tables(connection)
    connection.commit()
    state, current_owner = read_gate(connection, lock=action != "inspect")
    if current_owner is not None and current_owner != owner:
        raise ReleaseMigrationError("release_gate_owned_by_other_candidate")
    result = {"source": source, "target": target, "gate": state}
    if action == "inspect":
        return result | {"result": "schema_current" if source == target else "migration_pending"}
    if source != expected:
        raise ReleaseMigrationError("schema_changed")
    if action == "drain" and state == "open" and source != target:
        change(connection, "draining", owner)
        connection.commit()
        return result | {"gate": "draining", "result": "draining"}
    if action == "fence" and state == "draining":
        if inflight(connection) or not idle(connection):
            return result | {"result": "busy"}
        change(connection, "fenced", owner)
        connection.commit()
        return result | {"gate": "fenced", "result": "fenced"}
    if action == "reopen" and state == "fenced" and source == target and not inflight(connection) and idle(connection):
        change(connection, "open", None)
        connection.commit()
        return result | {"gate": "open", "result": "opened"}
    if action != "upgrade" or state != "fenced":
        raise ReleaseMigrationError("release_gate_transition_rejected")
    if source == target:
        raise ReleaseMigrationError("upgrade_not_pending")
    lock = "copilot-sandbox:sandbox:schema-release"
    if connection.scalar(text("SELECT GET_LOCK(:name, 0)"), {"name": lock}) != 1:
        raise ReleaseMigrationError("schema_lock_unavailable")
    # Commit the implicit read transaction without releasing the session lock.
    connection.commit()
    if (read_gate(connection, lock=True) != ("fenced", owner) or inflight(connection)
            or not idle(connection) or schema_path(connection, scripts) != (source, target)):
        raise ReleaseMigrationError("migration_precondition_changed")
    connection.commit()
    config.attributes["connection"] = connection
    command.upgrade(config, target)
    connection.commit()
    if schema_path(connection, scripts) != (target, target):
        raise ReleaseMigrationError("schema_not_current")
    return result | {"result": "migrated"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("preflight", "bootstrap", "inspect", "drain", "fence", "upgrade", "reopen"))
    parser.add_argument("correlation")
    parser.add_argument("sha")
    parser.add_argument("expected", nargs="?", default="")
    args = parser.parse_args()
    if (not re.fullmatch(r"[1-9][0-9]{0,19}-[1-9][0-9]{0,9}-(preflight|bootstrap|inspect|drain|fence[1-9][0-9]?|upgrade|reopen)", args.correlation)
            or not re.fullmatch(r"[0-9a-f]{40}", args.sha)
            or args.correlation.split("-")[2].rstrip("0123456789") != args.action
            or (args.action in ("preflight", "bootstrap", "inspect") and args.expected)
            or (args.action not in ("preflight", "bootstrap", "inspect")
                and not re.fullmatch(r"[a-zA-Z0-9_]{1,32}", args.expected))
            or not os.environ.get("MYSQL_HOST")):
        raise SystemExit("Invalid release migration target or arguments.")
    result = {"correlation": args.correlation, "action": args.action}
    try:
        url = database_url("sandbox_migrator")
        root = Path(__file__).resolve().parents[1]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))
        engine = create_engine(url, poolclass=NullPool, hide_parameters=True, connect_args=database_connect_args(url))
        try:
            with engine.connect() as connection:
                result |= migrate(connection, config, args.action, args.expected,
                                  f"{args.correlation.split('-')[0]}:{args.sha}")
        finally:
            engine.dispose()
    except (ReleaseMigrationError, GateError) as error:
        print("ACA_RELEASE " + json.dumps(result | {"result": str(error)}, separators=(",", ":")))
        raise SystemExit(1) from None
    except (ConfigurationError, SQLAlchemyError, CommandError, RuntimeError, OSError, ValueError):
        raise SystemExit("Release migration failed; reconcile the execution and schema before retry.") from None
    print("ACA_RELEASE " + json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
