import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .models import SandboxKeepaliveRules


RULE_ID = 1
MAX_RULES = 50
LOCK_WAIT_SECONDS = 3
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


class DomainRule(TypedDict):
    host: str
    enabled: bool


@dataclass(frozen=True)
class RulesSnapshot:
    version: int
    rules: list[DomainRule]
    updated_at: datetime

    @property
    def enabled_hosts(self) -> tuple[str, ...]:
        return tuple(rule["host"] for rule in self.rules if rule["enabled"])


class InvalidStoredRules(RuntimeError):
    pass


def normalize_rules(value: object) -> list[DomainRule]:
    if not isinstance(value, list) or len(value) > MAX_RULES:
        raise ValueError("Enter at most 50 rules.")
    result: list[DomainRule] = []
    seen: set[str] = set()
    for rule in value:
        if (not isinstance(rule, dict) or set(rule) != {"host", "enabled"}
                or not isinstance(rule["host"], str) or type(rule["enabled"]) is not bool):
            raise ValueError("Each rule needs a domain and a boolean enabled value.")
        raw = rule["host"].strip()
        host = raw.lower()
        labels = host.split(".")
        try:
            ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("IP addresses are not accepted.")
        if (not raw.isascii() or len(host) > 253 or len(labels) < 2 or labels[-1].isdigit()
                or not all(DNS_LABEL.fullmatch(label) for label in labels)):
            raise ValueError("Enter an exact DNS domain, without a URL, port, path or wildcard.")
        if host in seen:
            raise ValueError("Each domain may appear only once.")
        seen.add(host)
        result.append({"host": host, "enabled": rule["enabled"]})
    return result


def read_rules(database: Session | Connection, *, lock: bool = False, shared: bool = False) -> RulesSnapshot:
    statement = select(
        SandboxKeepaliveRules.version, SandboxKeepaliveRules.rules, SandboxKeepaliveRules.updated_at,
    ).where(SandboxKeepaliveRules.id == RULE_ID)
    if lock:
        statement = statement.with_for_update(read=shared)
    row = database.execute(statement).one_or_none()
    if row is None or type(row.version) is not int or row.version < 1:
        raise InvalidStoredRules("Keepalive rules are missing or invalid.")
    try:
        rules = normalize_rules(row.rules)
    except ValueError:
        raise InvalidStoredRules("Keepalive rules are invalid.") from None
    if rules != row.rules:
        raise InvalidStoredRules("Keepalive rules are not normalized.")
    return RulesSnapshot(row.version, rules, row.updated_at)


@contextmanager
def bounded_rule_lock(connection: Connection):
    if connection.dialect.name != "mysql":
        yield
        return
    previous = int(connection.exec_driver_sql("SELECT @@SESSION.innodb_lock_wait_timeout").scalar_one())
    connection.exec_driver_sql(f"SET SESSION innodb_lock_wait_timeout = {LOCK_WAIT_SECONDS}")
    try:
        yield
    finally:
        if not connection.invalidated:
            try:
                connection.exec_driver_sql(f"SET SESSION innodb_lock_wait_timeout = {previous}")
            except SQLAlchemyError:
                connection.invalidate()
                raise
