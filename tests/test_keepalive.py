import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.azure_sandboxes import AmbiguousOperationError, AzureSandboxCommandError, AzureSandboxError
from backend.keepalive import (
    ConditionalKeepaliveWorker, InvalidDecisions, invalidate_plan, match_decisions, maintain_history, register_plan,
)
from backend.keepalive_rules import bounded_rule_lock, read_rules
from backend.models import (
    Base, SandboxConditionalKeepalive as Plan, SandboxKeepaliveAttempt as Attempt,
    SandboxKeepaliveRules, SandboxRequest, SandboxResource, User, utcnow,
)


HOSTS = (
    "api.enterprise.githubcopilot.com", "api.business.githubcopilot.com",
    "telemetry.enterprise.githubcopilot.com", "telemetry.business.githubcopilot.com",
)


def decisions(*rows, denied=False):
    return {"properties": {"allowed": [] if denied else list(rows), "denied": list(rows) if denied else []}}


@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize("denied", [False, True])
def test_one_decision_suffices_for_each_host_and_policy(host, denied):
    end = utcnow()
    result, matched = match_decisions(decisions(
        {"host": host.upper(), "timestamp": (end - timedelta(seconds=2)).isoformat()},
        denied=denied,
    ), end - timedelta(seconds=180), end, HOSTS[:2])
    expected = ("matched", (host, "allowed")) if host in HOSTS[:2] and not denied else ("incomplete", None)
    assert (result, matched) == expected


@pytest.mark.parametrize("host", ["api.github.com", "api.enterprise.githubcopilot.com.evil.test",
                                  "telemetry.enterprise.githubcopilot.com."])
def test_other_hosts_never_match(host):
    end = utcnow()
    result, matched = match_decisions(decisions({"host": host, "timestamp": end.isoformat()}),
                                      end - timedelta(seconds=180), end, HOSTS[:2])
    assert matched is None
    assert result == "incomplete"


def test_truncated_positive_is_valid_but_invalid_payload_is_never_evidence():
    end = utcnow()
    row = {"host": HOSTS[0], "timestamp": end.isoformat()}
    assert match_decisions({"allowed": [row] * 50, "denied": []},
                           end - timedelta(seconds=180), end, HOSTS[:2])[0] == "matched"
    for payload in ({"allowed": [row]}, {"allowed": [row], "denied": "invalid"},
                    {"allowed": [row], "denied": [], "properties": {"allowed": []}},
                    {"allowed": [{"host": HOSTS[0], "timestamp": "2026-01-01"}], "denied": []}):
        with pytest.raises(InvalidDecisions):
            match_decisions(payload, end - timedelta(seconds=180), end, HOSTS[:2])


def test_priority_is_based_on_allowed_evidence_not_response_order_or_denied_coverage():
    end = utcnow()
    start = end - timedelta(seconds=180)

    def row(host, instant=end):
        return {"host": host, "timestamp": instant.isoformat()}

    payload = {"allowed": [row(HOSTS[1]), row(HOSTS[0], start)], "denied": []}
    assert match_decisions(payload, start, end, HOSTS[:2]) == ("matched", (HOSTS[0], "allowed"))
    assert match_decisions(payload, start, end, HOSTS[:2][::-1]) == ("matched", (HOSTS[1], "allowed"))
    payload["allowed"] = [row(HOSTS[1]), row(HOSTS[0], start - timedelta(seconds=1))]
    payload["denied"] = [row(HOSTS[0])]
    assert match_decisions(payload, start, end, HOSTS[:2]) == ("matched", (HOSTS[1], "allowed"))
    payload = {"allowed": [row("nonmatch.example")], "denied": [row(HOSTS[0], start)]}
    assert match_decisions(payload, start, end, HOSTS[:2]) == ("incomplete", None)
    payload["allowed"] = [row("nonmatch.example", start)]
    assert match_decisions(payload, start, end, HOSTS[:2]) == ("no_match", None)
    payload["nextLink"] = "not followed"
    assert match_decisions(payload, start, end, HOSTS[:2]) == ("incomplete", None)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'keepalive.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        session.add(SandboxKeepaliveRules(id=1, version=1, updated_at=utcnow(), rules=[
            {"host": host, "enabled": index < 2} for index, host in enumerate(HOSTS)
        ]))
    yield engine
    engine.dispose()


def add_resource(session, *, suffix, now, registered=True, sandbox_type="copilot", state="running"):
    owner = User(github_id=1000 + suffix, login=f"owner{suffix}")
    session.add(owner)
    session.flush()
    application = SandboxRequest(user_id=owner.id, status="approved", purpose="build", sandbox_type=sandbox_type,
                                 environment_name=f"env-{suffix}")
    session.add(application)
    session.flush()
    resource = SandboxResource(
        request_id=application.id, owner_user_id=owner.id, environment_name=f"env-{suffix}",
        azure_sandbox_id=f"azure-{suffix}", provisioning_status="completed",
        lifecycle_status=state, copilot_initialized_at=now if registered else None,
    )
    session.add(resource)
    session.flush()
    if registered:
        register_plan(session, resource, now=now - timedelta(seconds=181))
    session.commit()
    return resource.id


class FakeAzure:
    def __init__(self, resource_id):
        self.resource_id = resource_id
        self.state = "Running"
        self.second_state = None
        self.reads = 0
        self.egress = 0
        self.commands = []
        self.failure = None

    def get(self, sandbox_id):
        self.reads += 1
        return {"id": sandbox_id, "state": self.second_state if self.reads > 1 and self.second_state else self.state,
                "labels": {"platform-resource": self.resource_id}}

    def get_egress_decisions(self, sandbox_id):
        self.egress += 1
        return decisions({"host": HOSTS[0], "timestamp": (utcnow() - timedelta(seconds=1)).isoformat()})

    def execute_command(self, sandbox_id, *, command, args):
        self.commands.append((sandbox_id, command, args))
        if self.failure:
            raise self.failure
        return {"exitCode": 0, "stdout": "private output"}


def test_reconcile_platform_inventory_across_pages_and_restart(engine, monkeypatch):
    monkeypatch.setattr("backend.keepalive.SCAN_PAGE_SIZE", 1)
    now = utcnow()
    with Session(engine) as session:
        existing = add_resource(session, suffix=1, now=now)
        session.get(Plan, existing).interval_seconds = 300
        session.commit()
        old = add_resource(session, suffix=2, now=now, registered=False)
        stopped = add_resource(session, suffix=3, now=now, registered=False, state="stopped")
        add_resource(session, suffix=4, now=now, registered=False, sandbox_type="other")
        add_resource(session, suffix=5, now=now, registered=False, state="deleting")
    worker = ConditionalKeepaliveWorker(engine, None, worker_id="w", enabled=False)
    worker.reconcile_page()
    with Session(engine) as session:
        assert set(session.scalars(select(Plan.resource_id))) == {existing}
    worker.enabled = True
    worker.reconcile_page()
    with Session(engine) as session:
        assert len(session.scalars(select(Plan)).all()) == 2
    restarted = ConditionalKeepaliveWorker(engine, None, worker_id="restart", enabled=True)
    restarted.reconcile_page()
    restarted.reconcile_page()
    with Session(engine) as session:
        assert {p.resource_id: p.interval_seconds for p in session.scalars(select(Plan))} == {
            existing: 300, old: 180, stopped: 180,
        }
        assert session.get(Plan, old).next_check_at - session.get(Plan, old).enabled_at == timedelta(seconds=180)
        assert session.scalars(select(Attempt)).all() == []


@pytest.mark.parametrize("mismatch,egress,commands", [(None, 1, 1), ("label", 0, 0), ("second_id", 1, 0)])
def test_legacy_target_requires_exact_identity_on_both_reads(engine, mismatch, egress, commands):
    now = utcnow()
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=now, registered=False)

    class LegacyAzure(FakeAzure):
        def get(self, sandbox_id):
            payload = super().get(sandbox_id)
            payload["labels"] = {"platform-resource": "other"} if mismatch == "label" else {}
            if self.reads == 2 and mismatch == "second_id":
                payload["id"] = "unrelated"
            return payload

    azure = LegacyAzure(resource_id)
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)
    worker.reconcile_page()
    with Session(engine) as session:
        session.get(Plan, resource_id).next_check_at = now - timedelta(seconds=1)
        session.commit()
    assert worker.run_once()
    assert azure.egress == egress and len(azure.commands) == commands
    with Session(engine) as session:
        assert session.get(Plan, resource_id).last_outcome == ("identity_unverified" if mismatch else "matched")


def test_lease_owner_fits_column_for_long_container_hostnames(engine):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    worker_id = "ca-sandbox-keepalive--0000001-7dc7989bf4-9rrpt-0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
    worker = ConditionalKeepaliveWorker(engine, FakeAzure(resource_id), worker_id=worker_id, enabled=True)
    claim = worker._claim()
    assert claim is not None
    assert len(claim.lease_owner) <= Plan.lease_owner.type.length
    assert claim.lease_owner.endswith(claim.cycle_id)
    with Session(engine) as session:
        assert session.get(Plan, resource_id).lease_owner == claim.lease_owner


@pytest.mark.parametrize("state,second,egress,commands", [
    ("Stopped", None, 0, 0), ("Disabled", None, 0, 0),
    ("Running", "Stopped", 1, 0), ("Running", "Disabled", 1, 0),
    ("Running", None, 1, 1),
])
def test_double_running_gate_and_fixed_command(engine, state, second, egress, commands):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    azure = FakeAzure(resource_id)
    azure.state, azure.second_state = state, second
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)
    assert worker.run_once()
    assert azure.egress == egress
    assert azure.commands == ([("azure-1", "date", ["-u"])] if commands else [])
    with Session(engine) as session:
        attempts = session.scalars(select(Attempt)).all()
        assert len(attempts) == commands
        if commands:
            assert attempts[0].status == "succeeded"
            assert (attempts[0].matched_host, attempts[0].decision_type, attempts[0].rule_version) == (
                HOSTS[0], "allowed", 1,
            )
            assert "private output" not in repr(attempts[0].__dict__)
        assert not worker.run_once()


@pytest.mark.parametrize("failure,expected", [
    (AmbiguousOperationError("timeout"), "unknown"),
    (AzureSandboxCommandError(1), "failed"),
    (AzureSandboxError("rejected"), "failed"),
])
def test_command_failure_is_recorded_once_without_retry(engine, failure, expected):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    azure = FakeAzure(resource_id)
    azure.failure = failure
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)
    assert worker.run_once()
    with Session(engine) as session:
        assert session.scalar(select(Attempt)).status == expected
    assert not worker.run_once()
    assert len(azure.commands) == 1


def test_stopping_during_egress_invalidates_old_generation(engine):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    azure = FakeAzure(resource_id)
    original = azure.get_egress_decisions

    def stop_during_read(sandbox_id):
        with Session(engine) as session:
            session.get(SandboxResource, resource_id).lifecycle_status = "stopping"
            invalidate_plan(session, resource_id)
            session.commit()
        return original(sandbox_id)

    azure.get_egress_decisions = stop_during_read
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)
    assert worker.run_once()
    assert azure.commands == []
    with Session(engine) as session:
        assert session.scalars(select(Attempt)).all() == []


def test_unknown_or_wrong_remote_identity_never_reads_egress(engine):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    azure = FakeAzure(resource_id)
    azure.resource_id = "another-resource"
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)
    assert worker.run_once()
    assert azure.egress == 0 and azure.commands == []


def test_plan_is_per_resource_and_disabled_worker_never_contacts_azure(engine):
    with Session(engine) as session:
        first = add_resource(session, suffix=1, now=utcnow())
        second = add_resource(session, suffix=2, now=utcnow())
    azure = FakeAzure(first)
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=False)
    assert not worker.run_once()
    assert azure.reads == azure.egress == 0
    with Session(engine) as session:
        plans = session.scalars(select(Plan)).all()
        assert {p.resource_id for p in plans} == {first, second}
        assert all(p.interval_seconds == 180 for p in plans)


def test_history_retention_keeps_exact_boundary_and_finalizes_unknown(engine):
    now = utcnow()
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=now)
        for n, offset in enumerate((timedelta(days=90, seconds=1), timedelta(days=90), timedelta(days=89))):
            session.add(Attempt(id=f"attempt-{n}", cycle_id=f"cycle-{n}", resource_id=resource_id,
                                sandbox_id_snapshot="azure-1", created_at=now - offset,
                                recorded_at=now - offset, window_start_at=now - offset,
                                window_end_at=now - offset, interval_seconds=180,
                                status="dispatching" if n == 2 else "succeeded"))
        session.commit()
    assert maintain_history(engine, now=now) == 2
    with Session(engine) as session:
        entries = session.scalars(select(Attempt)).all()
        assert {entry.id for entry in entries} == {"attempt-1", "attempt-2"}
        assert next(entry for entry in entries if entry.id == "attempt-2").status == "unknown"


def test_next_round_uses_saved_rules_on_existing_targets_without_restarting(engine):
    now = utcnow()
    with Session(engine) as session:
        first = add_resource(session, suffix=1, now=now)
        second = add_resource(session, suffix=2, now=now)
        session.get(Plan, second).interval_seconds = 300
        session.commit()

    class ObservedAzure(FakeAzure):
        def get(self, sandbox_id):
            return {"id": sandbox_id, "state": "Running"}

        def get_egress_decisions(self, sandbox_id):
            tick = (utcnow() - timedelta(seconds=1)).isoformat()
            return decisions(*({"host": host, "timestamp": tick} for host in (HOSTS[2], "custom.example")))

    azure = ObservedAzure(first)
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)
    assert worker.run_once()
    assert worker.run_once()
    assert azure.commands == []
    with Session(engine) as session:
        rule_row = session.get(SandboxKeepaliveRules, 1)
        rule_row.version += 1
        rule_row.rules = [{"host": "custom.example", "enabled": True}, {"host": HOSTS[2], "enabled": True}]
        session.execute(update(Plan).values(next_check_at=now))
        session.commit()
    assert worker.run_once()
    assert worker.run_once()
    assert sorted(azure.commands) == [("azure-1", "date", ["-u"]), ("azure-2", "date", ["-u"])]
    with Session(engine) as session:
        attempts = session.scalars(select(Attempt)).all()
        assert {(a.resource_id, a.interval_seconds, a.rule_version, a.matched_host) for a in attempts} == {
            (first, 180, 2, "custom.example"), (second, 300, 2, "custom.example"),
        }


@pytest.mark.parametrize("missing", [False, True])
def test_no_egress_or_dispatch_if_all_rules_disabled_or_missing(engine, missing):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
        row = session.get(SandboxKeepaliveRules, 1)
        if missing:
            session.delete(row)
        else:
            row.rules = [{"host": HOSTS[0], "enabled": False}]
        session.commit()
    azure = FakeAzure(resource_id)
    assert ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True).run_once()
    assert azure.egress == 0 and azure.commands == []
    with Session(engine) as session:
        assert session.get(Plan, resource_id).last_outcome == (
            "rule_check_failed" if missing else "no_enabled_domains"
        )


@pytest.mark.parametrize("after_prepare", [False, True])
def test_rule_version_change_during_round_never_sends_old_match(engine, monkeypatch, after_prepare):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    azure = FakeAzure(resource_id)
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)

    def replace_rules():
        with Session(engine) as session:
            session.execute(update(SandboxKeepaliveRules).values(version=2, rules=[]))
            session.commit()

    if after_prepare:
        prepare = worker._prepare

        def update_after_prepare(*args):
            prepared = prepare(*args)
            replace_rules()
            return prepared

        monkeypatch.setattr(worker, "_prepare", update_after_prepare)
    else:
        observe = azure.get_egress_decisions

        def update_during_read(sandbox_id):
            evidence = observe(sandbox_id)
            replace_rules()
            return evidence

        monkeypatch.setattr(azure, "get_egress_decisions", update_during_read)
    assert worker.run_once()
    assert azure.commands == []
    assert not worker.run_once()
    with Session(engine) as session:
        attempt = session.scalar(select(Attempt))
        assert (attempt.status, attempt.error_code, attempt.rule_version, attempt.request_started_at) == (
            "not_sent", "rules_changed", 1, None,
        )


def test_guard_failure_after_intent_commit_does_not_send_command(engine, monkeypatch):
    with Session(engine) as session:
        resource_id = add_resource(session, suffix=1, now=utcnow())
    azure = FakeAzure(resource_id)
    worker = ConditionalKeepaliveWorker(engine, azure, worker_id="w", enabled=True)

    def read_with_failure(database, *, lock=False, shared=False):
        if lock:
            with Session(engine) as session:
                if session.scalar(select(Attempt.status)) == "dispatching":
                    raise OperationalError(None, None, RuntimeError("synthetic disconnect"))
        return read_rules(database, lock=lock, shared=shared)

    monkeypatch.setattr("backend.keepalive.read_rules", read_with_failure)
    assert worker.run_once()
    assert not azure.commands
    with Session(engine) as session:
        attempt = session.scalar(select(Attempt))
        assert (attempt.status, attempt.error_code, attempt.request_started_at) == (
            "not_sent", "rule_check_failed", None,
        )


def test_mysql_global_rules_save_cannot_commit_across_inflight_dispatch():
    value = os.environ.get("MYSQL_KEEPALIVE_TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set MYSQL_KEEPALIVE_TEST_DATABASE_URL to a fresh migrated sandbox_test_ database.")
    url = make_url(value)
    if url.get_backend_name() != "mysql" or not (url.database or "").startswith("sandbox_test_"):
        pytest.fail("The lock test requires a dedicated sandbox_test_ MySQL database.")
    engine = create_engine(url, hide_parameters=True, pool_size=4, max_overflow=0)
    entered = Event()
    release = Event()

    class PausedAzure(FakeAzure):
        def execute_command(self, sandbox_id, **kwargs):
            entered.set()
            assert release.wait(timeout=12)
            return super().execute_command(sandbox_id, **kwargs)

    def save():
        with Session(engine) as session, session.begin(), bounded_rule_lock(session.connection()):
            current = read_rules(session, lock=True)
            session.execute(update(SandboxKeepaliveRules).where(
                SandboxKeepaliveRules.version == current.version,
            ).values(version=current.version + 1, rules=[]))

    try:
        with Session(engine) as session:
            assert session.scalar(select(Plan)) is None, "Use a fresh isolated migrated database."
            resource_id = add_resource(session, suffix=1, now=utcnow())
        azure = PausedAzure(resource_id)
        worker = ConditionalKeepaliveWorker(engine, azure, worker_id="mysql-test", enabled=True)
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(worker.run_once)
            try:
                assert entered.wait(timeout=6)
                with Session(engine) as session:
                    assert session.scalar(select(Attempt)).status == "dispatching"
                with engine.connect() as other_guard, bounded_rule_lock(other_guard):
                    assert read_rules(other_guard, lock=True, shared=True).version == 1
                with pytest.raises(OperationalError) as failure:
                    save()
                assert failure.value.orig.args[0] == 1205
                with Session(engine) as session:
                    assert read_rules(session).version == 1
            finally:
                release.set()
            assert running.result(timeout=8)
        save()
        with Session(engine) as session:
            assert read_rules(session).version == 2
            assert session.scalar(select(Attempt)).status == "succeeded"
        assert len(azure.commands) == 1
    finally:
        engine.dispose()
