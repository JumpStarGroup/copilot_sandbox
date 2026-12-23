"""Conservative, separately scheduled conditional Sandbox activity."""

import argparse
import logging
import os
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import create_engine, delete, func, or_, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .azure_sandboxes import (
    AmbiguousOperationError, AzureSandboxCommandError, AzureSandboxError, create_client_from_env,
)
from .configuration import normalize_settings
from .database import database_connect_args, require_current_schema
from .keepalive_rules import InvalidStoredRules, bounded_rule_lock, read_rules
from .models import SandboxConditionalKeepalive as Plan
from .models import SandboxKeepaliveAttempt as Attempt
from .models import SandboxRequest, SandboxResource, utcnow


LOG = logging.getLogger(__name__)
RETENTION = timedelta(days=90)
LEASE = timedelta(seconds=300)
DISPATCH_BUDGET = timedelta(seconds=45)
SCAN_PAGE_SIZE = 100
SCAN_PAUSE_SECONDS = 30


class InvalidDecisions(ValueError):
    pass


def match_decisions(payload: dict, start: datetime, end: datetime, enabled_hosts: tuple[str, ...]):
    if not isinstance(payload, dict):
        raise InvalidDecisions("Unexpected egress decision response shape.")
    lists = {}
    truncated = False

    def collect(node, depth):
        nonlocal truncated
        if depth > 4 or not isinstance(node, dict):
            raise InvalidDecisions("Unexpected egress decision response shape.")
        for key, value in node.items():
            if key in ("allowed", "denied"):
                if key in lists or not isinstance(value, list) or len(value) > 50:
                    raise InvalidDecisions("Duplicate or invalid egress decision list.")
                lists[key] = value
            elif key in ("nextLink", "@odata.nextLink", "truncated", "hasMore") and value:
                truncated = True
            elif isinstance(value, dict):
                collect(value, depth + 1)
            elif depth == 0 and key in ("value", "properties"):
                raise InvalidDecisions("Unexpected egress decision response shape.")
    collect(payload, 0)
    if set(lists) != {"allowed", "denied"}:
        raise InvalidDecisions("Egress decision lists are missing.")
    observed = set()
    earliest = None
    allowed = lists["allowed"]
    for row in allowed:
        if not isinstance(row, dict) or not isinstance(row.get("host"), str):
            raise InvalidDecisions("Invalid egress decision row.")
        host = row["host"]
        if not host or not host.isascii() or len(host) > 255 or any(char.isspace() for char in host):
            raise InvalidDecisions("Invalid egress decision host.")
        raw = row.get("timestamp")
        if not isinstance(raw, str):
            raise InvalidDecisions("Invalid egress decision timestamp.")
        try:
            instant = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            raise InvalidDecisions("Invalid egress decision timestamp.") from None
        if instant.tzinfo is None:
            raise InvalidDecisions("Egress decision timestamp lacks timezone.")
        instant = instant.astimezone(timezone.utc)
        if instant > end + timedelta(seconds=30):
            raise InvalidDecisions("Egress decision timestamp is in the future.")
        earliest = instant if earliest is None else min(earliest, instant)
        if start <= instant <= end:
            observed.add(host.lower())
    for host in enabled_hosts:
        if host in observed:
            return "matched", (host, "allowed")
    if truncated or len(allowed) == 50 or earliest is None or earliest > start:
        return "incomplete", None
    return "no_match", None


def register_plan(session: Session, resource: SandboxResource, *, now: datetime) -> None:
    if resource.azure_sandbox_id is None:
        raise ValueError("A completed Sandbox must have an Azure ID.")
    # Both callers hold the resource row lock before checking the plan.
    if session.get(Plan, resource.id, with_for_update=True) is not None:
        return
    session.add(Plan(
        resource_id=resource.id, status="active", interval_seconds=180,
        enabled_at=now, configured_at=now, next_check_at=now + timedelta(seconds=180),
    ))


def invalidate_plan(session: Session, resource_id: str, *, disable: bool = False) -> None:
    now = utcnow()
    session.execute(update(Plan).where(Plan.resource_id == resource_id).values(
        generation=Plan.generation + 1, lease_owner=None, lease_expires_at=None,
        **({"status": "disabled", "disabled_at": now} if disable else {}),
    ))


def reset_plan_after_resume(session: Session, resource_id: str) -> None:
    now = utcnow()
    plan = session.get(Plan, resource_id, with_for_update=True)
    if plan is not None and plan.status == "active":
        plan.generation += 1
        plan.next_check_at = now + timedelta(seconds=plan.interval_seconds)
        plan.lease_owner = None
        plan.lease_expires_at = None


@dataclass(frozen=True)
class Claim:
    resource_id: str
    cycle_id: str
    generation: int
    interval_seconds: int
    lease_owner: str


def candidate_conditions():
    return (
        SandboxRequest.sandbox_type == "copilot",
        SandboxResource.azure_sandbox_id.is_not(None),
        SandboxResource.azure_sandbox_id != "",
        SandboxResource.provisioning_status == "completed",
        SandboxResource.lifecycle_status.not_in(("deleting", "deleted")),
        or_(SandboxResource.operation_type.is_(None), SandboxResource.operation_type != "delete"),
    )


def _candidate_resources():
    return select(SandboxResource).join(SandboxRequest).where(*candidate_conditions())


def _eligible(resource: SandboxResource | None) -> bool:
    return bool(resource and resource.azure_sandbox_id and resource.lifecycle_status == "running"
                and resource.provisioning_status == "completed" and resource.operation_type is None
                and resource.application and resource.application.sandbox_type == "copilot")


class ConditionalKeepaliveWorker:
    def __init__(self, engine, client, *, worker_id: str, enabled: bool):
        self.engine, self.client, self.worker_id, self.enabled = engine, client, worker_id, enabled
        self._scan_cursor: str | None = None
        self._scan_after = 0.0

    def reconcile_page(self) -> None:
        if not self.enabled:
            return
        with Session(self.engine) as session:
            candidates = _candidate_resources().where(
                ~select(Plan.resource_id).where(Plan.resource_id == SandboxResource.id).exists()
            )
            if self._scan_cursor is not None:
                candidates = candidates.where(SandboxResource.id > self._scan_cursor)
            ids = session.scalars(candidates.with_only_columns(SandboxResource.id)
                                  .order_by(SandboxResource.id).limit(SCAN_PAGE_SIZE)).all()
            for resource_id in ids:
                resource = session.scalar(_candidate_resources().where(SandboxResource.id == resource_id)
                                          .with_for_update())
                if resource is not None:
                    register_plan(session, resource, now=utcnow())
            session.commit()
        if len(ids) == SCAN_PAGE_SIZE:
            self._scan_cursor = ids[-1]
        else:
            self._scan_cursor = None
            self._scan_after = time.monotonic() + SCAN_PAUSE_SECONDS

    def _claim(self) -> Claim | None:
        now = utcnow()
        with Session(self.engine) as session:
            candidate = session.execute(select(Plan.resource_id, Plan.generation, Plan.interval_seconds)
                .where(Plan.status == "active", Plan.next_check_at <= now,
                       or_(Plan.lease_expires_at.is_(None), Plan.lease_expires_at < now))
                .order_by(Plan.next_check_at, Plan.resource_id).limit(1)).first()
            if candidate is None:
                return None
            resource_id, generation, interval = candidate
            cycle_id = str(uuid4())
            # The per-cycle UUID keeps the owner unique; trim the worker_id prefix to fit the column.
            prefix_limit = Plan.lease_owner.type.length - len(cycle_id) - 1
            lease_owner = f"{self.worker_id[:prefix_limit]}-{cycle_id}"
            claimed = session.execute(update(Plan).where(
                Plan.resource_id == resource_id, Plan.generation == generation,
                Plan.status == "active", Plan.next_check_at <= now,
                or_(Plan.lease_expires_at.is_(None), Plan.lease_expires_at < now),
            ).values(lease_owner=lease_owner, lease_expires_at=now + LEASE,
                     next_check_at=now + timedelta(seconds=interval)))
            session.commit()
            return Claim(resource_id, cycle_id, generation, interval, lease_owner) if claimed.rowcount == 1 else None

    @staticmethod
    def _owned(plan: Plan | None, claim: Claim) -> bool:
        return bool(plan and plan.status == "active" and plan.generation == claim.generation
                    and plan.lease_owner == claim.lease_owner and plan.lease_expires_at
                    and plan.lease_expires_at.replace(tzinfo=timezone.utc) > utcnow())

    def _resource(self, claim: Claim):
        with Session(self.engine) as session:
            plan = session.get(Plan, claim.resource_id)
            resource = session.get(SandboxResource, claim.resource_id)
            if not self._owned(plan, claim) or not _eligible(resource):
                return None
            return resource.azure_sandbox_id

    def _gate(self, sandbox_id: str, resource_id: str) -> str | None:
        remote = self.client.get(sandbox_id)
        if not isinstance(remote, dict) or remote.get("id") != sandbox_id:
            return "identity_unverified"
        labels = remote.get("labels", {})
        if not isinstance(labels, dict) or labels.get("platform-resource", resource_id) != resource_id:
            return "identity_unverified"
        return None if remote.get("state") == "Running" else "skipped_not_running"

    def _record_outcome(self, claim: Claim, outcome: str, *, matched=None, error=None):
        with Session(self.engine) as session:
            session.execute(update(Plan).where(
                Plan.resource_id == claim.resource_id, Plan.lease_owner == claim.lease_owner,
                Plan.generation == claim.generation,
            ).values(last_check_at=utcnow(), last_outcome=outcome,
                     last_matched_host=matched[0] if matched else None,
                     last_decision=matched[1] if matched else None,
                     last_error_code=error, lease_owner=None, lease_expires_at=None))
            session.commit()
        if error:
            LOG.warning("Keepalive check failed: %s", error)

    def _prepare(self, claim: Claim, sandbox_id: str, window_start: datetime, end: datetime,
                 matched: tuple[str, str], rules_version: int):
        with Session(self.engine) as session, session.begin(), bounded_rule_lock(session.connection()):
            resource = session.get(SandboxResource, claim.resource_id, with_for_update=True)
            plan = session.get(Plan, claim.resource_id, with_for_update=True)
            if not self._owned(plan, claim) or not _eligible(resource) or resource.azure_sandbox_id != sandbox_id:
                return False
            now = utcnow()
            session.add(Attempt(cycle_id=claim.cycle_id, resource_id=claim.resource_id,
                                sandbox_id_snapshot=sandbox_id, created_at=now, recorded_at=now,
                                window_start_at=window_start, window_end_at=end,
                                interval_seconds=claim.interval_seconds, status="prepared",
                                matched_host=matched[0], decision_type=matched[1], rule_version=rules_version))
            session.flush()
            return True

    def _dispatch(self, claim: Claim, sandbox_id: str) -> datetime | None:
        with Session(self.engine) as session, session.begin(), bounded_rule_lock(session.connection()):
            resource = session.get(SandboxResource, claim.resource_id, with_for_update=True)
            plan = session.get(Plan, claim.resource_id, with_for_update=True)
            if not self._owned(plan, claim) or not _eligible(resource) or resource.azure_sandbox_id != sandbox_id:
                return None
            now = utcnow()
            if plan.lease_expires_at.replace(tzinfo=timezone.utc) < now + DISPATCH_BUDGET:
                return None
            updated = session.execute(update(Attempt).where(
                Attempt.cycle_id == claim.cycle_id, Attempt.status == "prepared",
            ).values(status="dispatching", recorded_at=now, request_started_at=now))
            return plan.lease_expires_at.replace(tzinfo=timezone.utc) if updated.rowcount == 1 else None

    def _finish(self, claim: Claim, status: str, error: str | None, matched: tuple[str, str]):
        with Session(self.engine) as session:
            now = utcnow()
            session.execute(update(Attempt).where(
                Attempt.cycle_id == claim.cycle_id, Attempt.status == "dispatching",
            ).values(status=status, error_code=error, finished_at=now))
            session.execute(update(Plan).where(
                Plan.resource_id == claim.resource_id, Plan.lease_owner == claim.lease_owner,
                Plan.generation == claim.generation,
            ).values(last_command_at=now, last_command_outcome=status,
                     last_outcome="matched", last_check_at=now, last_error_code=error,
                     last_matched_host=matched[0], last_decision=matched[1],
                     lease_owner=None, lease_expires_at=None))
            session.commit()

    def _mark_not_sent(self, claim: Claim, outcome: str):
        with Session(self.engine) as session, session.begin(), bounded_rule_lock(session.connection()):
            session.execute(update(Attempt).where(
                Attempt.cycle_id == claim.cycle_id, Attempt.status.in_(("prepared", "dispatching")),
            ).values(status="not_sent", error_code=outcome, finished_at=utcnow(),
                     recorded_at=Attempt.created_at, request_started_at=None))
        self._record_outcome(claim, outcome, error=None if outcome == "rules_changed" else outcome)

    def _guarded_dispatch(self, claim: Claim, sandbox_id: str, rules_version: int) -> tuple[str, str | None]:
        result: tuple[str, str | None] = ("not_sent", "rule_check_failed")
        try:
            with self.engine.connect() as guard, bounded_rule_lock(guard):
                if read_rules(guard, lock=True, shared=True).version != rules_version:
                    return "not_sent", "rules_changed"
                lease_expires_at = self._dispatch(claim, sandbox_id)
                if lease_expires_at is None:
                    return "not_sent", "dispatch_gate_closed"
                # Check the original guard connection after committing the independent intent transaction.
                if read_rules(guard, lock=True, shared=True).version != rules_version:
                    return "not_sent", "rules_changed"
                if lease_expires_at < utcnow() + DISPATCH_BUDGET:
                    return "not_sent", "dispatch_gate_closed"
                result = self._send_command(sandbox_id)
        except (SQLAlchemyError, InvalidStoredRules):
            LOG.warning("Keepalive rule guard unavailable.")
        return result

    def _send_command(self, sandbox_id: str) -> tuple[str, str | None]:
        try:
            self.client.execute_command(sandbox_id, command="date", args=["-u"])
        except AmbiguousOperationError:
            return "unknown", "command_outcome_unknown"
        except AzureSandboxCommandError:
            return "failed", "command_exit_nonzero"
        except AzureSandboxError:
            return "failed", "command_rejected"
        return "succeeded", None

    def run_once(self) -> bool:
        if not self.enabled:
            return False
        if time.monotonic() >= self._scan_after:
            self.reconcile_page()
        claim = self._claim()
        if claim is None:
            return False
        sandbox_id = self._resource(claim)
        if sandbox_id is None:
            self._record_outcome(claim, "skipped_not_running")
            return True
        try:
            with Session(self.engine) as session:
                rules = read_rules(session)
        except InvalidStoredRules:
            self._record_outcome(claim, "rule_check_failed", error="rule_check_failed")
            return True
        enabled_hosts = rules.enabled_hosts
        if not enabled_hosts:
            self._record_outcome(claim, "no_enabled_domains")
            return True
        try:
            gate = self._gate(sandbox_id, claim.resource_id)
            if gate:
                self._record_outcome(claim, gate, error=gate if gate == "identity_unverified" else None)
                return True
            if self._resource(claim) != sandbox_id:
                self._record_outcome(claim, "skipped_not_running")
                return True
            end = utcnow()
            start = end - timedelta(seconds=claim.interval_seconds)
            result, matched = match_decisions(self.client.get_egress_decisions(sandbox_id), start, end, enabled_hosts)
        except (AzureSandboxError, InvalidDecisions, ValueError):
            self._record_outcome(claim, "read_failed", error="egress_or_state_read_failed")
            return True
        if matched is None:
            self._record_outcome(claim, result)
            return True
        try:
            gate = self._gate(sandbox_id, claim.resource_id)
            if gate:
                self._record_outcome(claim, gate, error=gate if gate == "identity_unverified" else None)
                return True
        except AzureSandboxError:
            self._record_outcome(claim, "read_failed", error="state_read_failed")
            return True
        try:
            prepared = self._prepare(claim, sandbox_id, start, end, matched, rules.version)
        except SQLAlchemyError:
            self._record_outcome(claim, "dispatch_gate_closed", error="prepare_unavailable")
            return True
        if not prepared:
            self._record_outcome(claim, "skipped_not_running")
            return True
        status, error = self._guarded_dispatch(claim, sandbox_id, rules.version)
        if status == "not_sent":
            self._mark_not_sent(claim, error or "dispatch_gate_closed")
            return True
        self._finish(claim, status, error, matched)
        if error:
            LOG.warning("Keepalive command result: %s", error)
        return True


def maintain_history(engine, *, now: datetime | None = None, batch_size: int = 100,
                     preserve_unknown: bool = False) -> int:
    now = now or utcnow()
    with Session(engine) as session:
        expired = session.scalars(select(Attempt).where(
            Attempt.status.in_(("prepared", "dispatching")),
            Attempt.created_at < now - LEASE,
        ).order_by(Attempt.created_at).limit(batch_size)).all()
        for item in expired:
            item.status = "not_sent" if item.status == "prepared" else "unknown"
            item.error_code = "lease_expired"
            item.finished_at = now
        session.flush()
        ids = session.scalars(select(Attempt.id).where(
            Attempt.recorded_at < now - RETENTION,
            Attempt.status.in_(("not_sent", "succeeded", "failed") if preserve_unknown
                               else ("not_sent", "unknown", "succeeded", "failed")),
        ).order_by(Attempt.recorded_at, Attempt.id).limit(batch_size)).all()
        if ids:
            session.execute(delete(Attempt).where(Attempt.id.in_(ids)))
        session.commit()
        return len(expired) + len(ids)


def main():
    from .aca_readiness import Readiness, enabled as readiness_enabled
    from .aca_release_gate import activity, enabled as gate_enabled, verify_gate

    parser = argparse.ArgumentParser()
    parser.add_argument("--healthcheck", action="store_true")
    args = parser.parse_args()
    settings = normalize_settings(os.environ)
    database_url = settings.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is required.")
    enabled = settings["CONDITIONAL_KEEPALIVE_ENABLED"] == "true"
    mysql = make_url(database_url).get_backend_name() == "mysql"
    if enabled and not mysql:
        raise SystemExit("Enabled conditional keepalive requires MySQL rule locking.")
    connect_args = {"connect_timeout": 5, "read_timeout": 10, "write_timeout": 10} if mysql else {}
    connect_args.update(database_connect_args(database_url))
    engine = create_engine(database_url, pool_pre_ping=True, hide_parameters=True, connect_args=connect_args)
    require_current_schema(engine)
    with Session(engine) as session:
        read_rules(session)
    if args.healthcheck:
        return
    client = create_client_from_env(request_timeout=(5, 20)) if enabled else None
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    worker = ConditionalKeepaliveWorker(engine, client, worker_id=f"{socket.gethostname()}-{uuid4()}",
                                        enabled=enabled)
    required = gate_enabled()
    if required:
        verify_gate(engine)
    readiness = Readiness() if required or readiness_enabled() else None
    last_cleanup = None
    while True:
        now = utcnow()
        if last_cleanup is None or now - last_cleanup >= timedelta(hours=24):
            while True:
                with activity(engine, "keepalive", required) as allowed:
                    remaining = maintain_history(engine, now=now, preserve_unknown=required) if allowed else 0
                if not remaining:
                    if allowed:
                        last_cleanup = now
                    break
        with activity(engine, "keepalive", required) as allowed:
            if readiness:
                readiness.working()
            worked = allowed and worker.run_once()
        if readiness:
            readiness.healthy()
        if not worked:
            time.sleep(2)


if __name__ == "__main__":
    main()
