import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.database import require_current_schema
from backend.models import AuditEntry, SandboxRequest, SandboxResource, User, new_uuid, utcnow
from backend.service import (
    ConflictError,
    decide_request,
    enqueue_activation,
    enqueue_resource_operation,
    reconcile_created_resource,
    refresh_resource_status,
    retry_resource,
    submit_request,
)
from backend.worker import SandboxWorker, claim_next


MYSQL_URL = os.environ.get("MYSQL_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not MYSQL_URL, reason="Set MYSQL_TEST_DATABASE_URL to run MySQL integration tests.")


def test_mysql_concurrency_and_resume_authorization():
    assert MYSQL_URL is not None
    url = make_url(MYSQL_URL)
    if not url.database or not url.database.startswith("sandbox_test_"):
        pytest.fail("MySQL integration tests require a dedicated sandbox_test_ database.")
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    require_current_schema(engine, attempts=1)
    token = uuid4().hex[:16]
    request_id = None
    user_ids = []
    try:
        with Session(engine, expire_on_commit=False) as db:
            pending = db.scalar(
                select(func.count()).select_from(SandboxResource).where(SandboxResource.operation_type.is_not(None))
            )
            assert pending == 0, "The dedicated test database must not contain pending operations."
            owner = User(github_id=uuid4().int % (2**62), login=f"test{token}", copilot_authorized=True)
            admin = User(github_id=uuid4().int % (2**62), login=f"admin{token}")
            db.add_all([owner, admin])
            db.commit()
            user_ids = [owner.id, admin.id]
            request_id = submit_request(db, owner, "MySQL concurrency test").id

        assert request_id is not None
        review_barrier = Barrier(2)

        def review():
            with Session(engine, expire_on_commit=False) as db:
                actor = db.get(User, user_ids[1])
                assert actor is not None
                review_barrier.wait(timeout=10)
                try:
                    decide_request(db, actor, request_id, "approve")
                    return "approved"
                except ConflictError:
                    return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda _: review(), range(2))) == ["approved", "conflict"]

        with Session(engine) as db:
            resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == request_id))
            assert resource is not None
            resource_id = resource.id

        activation_barrier = Barrier(2)

        def activate():
            with Session(engine, expire_on_commit=False) as db:
                owner = db.get(User, user_ids[0])
                assert owner is not None
                activation_barrier.wait(timeout=10)
                return enqueue_activation(db, owner, resource_id).operation_id

        with ThreadPoolExecutor(max_workers=2) as pool:
            operations = list(pool.map(lambda _: activate(), range(2)))
        assert operations[0] and operations[0] == operations[1]

        with Session(engine) as db:
            resource = db.get(SandboxResource, resource_id)
            assert resource is not None
            assert db.scalar(
                select(func.count()).select_from(AuditEntry)
                .where(AuditEntry.request_id == request_id, AuditEntry.action == "activation_requested")
            ) == 1
            resource.next_attempt_at = utcnow() - timedelta(seconds=2)
            db.commit()

        claim_barrier = Barrier(2)

        def claim(worker_id):
            with Session(engine) as db:
                claim_barrier.wait(timeout=10)
                return claim_next(db, worker_id=worker_id, lease_seconds=120)

        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(claim, ("mysql-worker-1", "mysql-worker-2")))
        assert sum(value is not None for value in claims) == 1

        with Session(engine) as db:
            resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == request_id))
            owner = db.get(User, user_ids[0])
            assert resource is not None and owner is not None
            owner.copilot_auth_status = "expired"
            resource.device_auth_status = "legacy"
            resource.provisioning_status = "completed"
            resource.lifecycle_status = "resuming"
            db.flush()
            db.execute(
                update(SandboxResource).where(SandboxResource.id == resource.id)
                .values(**SandboxWorker._resumed_values())
                .execution_options(synchronize_session=False)
            )
            db.commit()
            db.refresh(resource)
            assert resource.provisioning_status == "awaiting_reauthorization"
            assert resource.readiness_status == "not_ready"

        class FakeLifecycleAzure:
            def __init__(self):
                self.state = "Running"

            def create(self, **kwargs):
                raise AssertionError("This test must not create a Sandbox.")

            def get(self, sandbox_id):
                return {"id": sandbox_id, "state": self.state}

            def stop(self, sandbox_id):
                self.state = "Stopped"
                return {"id": "snapshot"}

            def resume(self, sandbox_id):
                self.state = "Running"
                return {"id": sandbox_id, "state": "Running"}

            def delete(self, sandbox_id):
                raise AssertionError("This test must not delete a Sandbox.")

        with Session(engine, expire_on_commit=False) as db:
            resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == request_id))
            owner = db.get(User, user_ids[0])
            assert resource is not None and owner is not None
            resource.azure_sandbox_id = f"mysql-test-{token}"
            resource.failed_operation_type = "initialize"
            resource.last_error_code = "host_initialization_failed"
            resource.lease_owner = None
            resource.lease_expires_at = None
            db.commit()
            resource_id = resource.id
            enqueue_resource_operation(db, owner, resource_id, "stop")
            resource.next_attempt_at = utcnow() - timedelta(seconds=2)
            db.commit()

        worker = SandboxWorker(engine, FakeLifecycleAzure(), disk_name="test", worker_id="mysql-test")
        assert worker.run_once()
        with Session(engine) as db:
            resource = db.get(SandboxResource, resource_id)
            assert resource is not None
            assert resource.lifecycle_status == "stopping"
            resource.next_attempt_at = utcnow() - timedelta(seconds=2)
            db.commit()
        assert worker.run_once()
        with Session(engine, expire_on_commit=False) as db:
            resource = db.get(SandboxResource, resource_id)
            owner = db.get(User, user_ids[0])
            assert resource is not None and owner is not None
            assert resource.lifecycle_status == "stopped"
            assert resource.failed_operation_type == "initialize"
            assert resource.last_error_code == "host_initialization_failed"
            owner.copilot_authorized = True
            resource.provisioning_status = "failed"
            db.commit()
            enqueue_resource_operation(db, owner, resource_id, "resume")
            resource.next_attempt_at = utcnow() - timedelta(seconds=2)
            db.commit()

        assert worker.run_once()
        with Session(engine, expire_on_commit=False) as db:
            resource = db.get(SandboxResource, resource_id)
            admin = db.get(User, user_ids[1])
            assert resource is not None and admin is not None
            assert resource.lifecycle_status == "running"
            assert resource.provisioning_status == "failed"
            assert resource.readiness_status == "not_ready"
            assert resource.failed_operation_type == "initialize"
            assert resource.last_error_code == "host_initialization_failed"
            retry_resource(db, admin, resource_id)
            assert resource.operation_type == "initialize"
    finally:
        if request_id is not None or user_ids:
            with Session(engine) as db:
                if request_id is not None:
                    db.execute(delete(AuditEntry).where(AuditEntry.request_id == request_id))
                    db.execute(delete(SandboxResource).where(SandboxResource.request_id == request_id))
                    db.execute(delete(SandboxRequest).where(SandboxRequest.id == request_id))
                db.execute(delete(User).where(User.id.in_(user_ids)))
                db.commit()
        engine.dispose()


def test_mysql_concurrent_create_reconciliation():
    assert MYSQL_URL is not None
    url = make_url(MYSQL_URL)
    if not url.database or not url.database.startswith("sandbox_test_"):
        pytest.fail("MySQL integration tests require a dedicated sandbox_test_ database.")
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    require_current_schema(engine, attempts=1)
    token = uuid4().hex[:16]
    request_id = None
    user_ids = []
    try:
        with Session(engine, expire_on_commit=False) as db:
            owner = User(github_id=uuid4().int % (2**62), login=f"test{token}", copilot_authorized=True)
            admin = User(github_id=uuid4().int % (2**62), login=f"admin{token}")
            db.add_all([owner, admin])
            db.commit()
            user_ids = [owner.id, admin.id]
            request_id = submit_request(db, owner, "MySQL reconciliation test").id
            decide_request(db, admin, request_id, "approve")
            resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == request_id))
            assert resource is not None
            resource_id = resource.id
            original_operation_id = new_uuid()
            resource.operation_id = original_operation_id
            resource.device_auth_status = "legacy"
            resource.operation_type = None
            resource.operation_stage = "reconciliation_required"
            resource.provisioning_status = "needs_reconciliation"
            resource.failed_operation_type = "create"
            db.commit()

        barrier = Barrier(2)

        def reconcile():
            with Session(engine, expire_on_commit=False) as db:
                admin = db.get(User, user_ids[1])
                assert admin is not None
                barrier.wait(timeout=10)
                try:
                    reconcile_created_resource(db, admin, resource_id, f"candidate-{token}")
                    return "accepted"
                except ConflictError:
                    return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda _: reconcile(), range(2))) == ["accepted", "conflict"]

        with Session(engine) as db:
            resource = db.get(SandboxResource, resource_id)
            assert resource is not None
            resource.next_attempt_at = utcnow() - timedelta(seconds=2)
            db.commit()

        class FakeReconciliationAzure:
            def __init__(self):
                self.state = "Running"
                self.read_ids = []

            def create(self, **kwargs):
                raise AssertionError("Reconciliation must not create a Sandbox.")

            def get(self, sandbox_id):
                self.read_ids.append(sandbox_id)
                return {
                    "id": sandbox_id, "state": self.state,
                    "labels": {"platform-resource": resource_id, "platform-operation": original_operation_id},
                }

            def stop(self, sandbox_id):
                raise AssertionError("Reconciliation must not stop a Sandbox.")

            def resume(self, sandbox_id):
                raise AssertionError("Reconciliation must not resume a Sandbox.")

            def delete(self, sandbox_id):
                raise AssertionError("Reconciliation must not delete a Sandbox.")

        azure = FakeReconciliationAzure()
        worker = SandboxWorker(engine, azure, disk_name="test", worker_id="mysql-reconcile")
        assert worker.run_once()
        with Session(engine, expire_on_commit=False) as db:
            resource = db.get(SandboxResource, resource_id)
            owner = db.get(User, user_ids[0])
            assert resource is not None and owner is not None
            assert resource.azure_sandbox_id == f"candidate-{token}"
            assert resource.operation_id == original_operation_id
            assert resource.failed_operation_type == "initialize"
            assert resource.readiness_status == "not_ready"
            refresh_resource_status(db, owner, resource_id)
            resource.next_attempt_at = utcnow() - timedelta(seconds=2)
            db.commit()
        azure.state = "Stopped"
        assert worker.run_once()
        with Session(engine) as db:
            resource = db.get(SandboxResource, resource_id)
            assert resource is not None
            assert resource.lifecycle_status == "stopped"
            assert resource.failed_operation_type == "initialize"
            assert resource.last_error_code == "host_initialization_required"
        assert azure.read_ids == [f"candidate-{token}", f"candidate-{token}"]
    finally:
        if request_id is not None or user_ids:
            with Session(engine) as db:
                if request_id is not None:
                    db.execute(delete(AuditEntry).where(AuditEntry.request_id == request_id))
                    db.execute(delete(SandboxResource).where(SandboxResource.request_id == request_id))
                    db.execute(delete(SandboxRequest).where(SandboxRequest.id == request_id))
                db.execute(delete(User).where(User.id.in_(user_ids)))
                db.commit()
        engine.dispose()
