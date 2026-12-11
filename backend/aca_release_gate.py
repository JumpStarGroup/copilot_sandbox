"""Durable, opt-in coordination of application work with ACA maintenance."""

import os
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import text


class GateError(RuntimeError):
    pass


def enabled():
    value = os.getenv("ACA_RELEASE_GATE_REQUIRED", "false")
    if value not in {"true", "false"}:
        raise GateError("invalid_release_gate_configuration")
    return value == "true"


def read_gate(connection, *, lock=False):
    if connection.dialect.name != "mysql":
        raise GateError("release_gate_requires_mysql")
    row = connection.execute(text(
        "SELECT protocol, state, owner FROM aca_release_gate WHERE id = 1"
        + (" FOR UPDATE" if lock else "")
    )).one_or_none()
    if (row is None or row.protocol != 2 or row.state not in {"open", "draining", "fenced"}
            or (row.state == "open") != (row.owner is None)):
        raise GateError("invalid_release_gate_state")
    return row.state, row.owner


def verify_gate(engine):
    with engine.connect() as conn:
        validate_tables(conn)


def validate_tables(connection):
    read_gate(connection)
    engines = dict(connection.execute(text(
        "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME IN ('aca_release_gate', 'aca_release_inflight')"
    )).all())
    if engines != {"aca_release_gate": "InnoDB", "aca_release_inflight": "InnoDB"}:
        raise GateError("release_gate_requires_innodb_tables")
    inflight(connection)


def inflight(connection):
    return bool(connection.scalar(text(
        "SELECT EXISTS(SELECT 1 FROM aca_release_inflight WHERE kind = 'work')"
    )))


def admit(engine, component):
    activity = uuid4().hex
    with engine.begin() as conn:
        state, _ = read_gate(conn, lock=True)
        if state != "open" and not (state == "draining" and component == "worker"):
            return None
        conn.execute(text(
            "INSERT INTO aca_release_inflight (id, kind, component, started_at) "
            "VALUES (:id, 'work', :component, UTC_TIMESTAMP(6))"
        ), {"id": activity, "component": component})
    return activity


def finish(engine, activity):
    with engine.begin() as conn:
        result = conn.execute(text(
            "DELETE FROM aca_release_inflight WHERE id = :id AND kind = 'work'"
        ), {"id": activity})
        if result.rowcount != 1:
            raise GateError("release_activity_missing")


@contextmanager
def activity(engine, component, required):
    identifier = admit(engine, component) if required else None
    yield not required or identifier is not None
    if identifier is not None:
        finish(engine, identifier)


def change(connection, state, owner):
    connection.execute(text(
        "UPDATE aca_release_gate SET state = :state, owner = :owner WHERE id = 1"
    ), {"state": state, "owner": owner})
