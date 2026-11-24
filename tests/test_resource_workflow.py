from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.models import AuditEntry, Base, SandboxRequest, SandboxResource, User
from backend.service import (
    ConflictError,
    ForbiddenError,
    cancel_activation,
    confirm_readiness,
    decide_request,
    enqueue_activation,
    enqueue_resource_operation,
    refresh_resource_status,
    retry_resource,
    submit_request,
    withdraw_request,
)


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'workflow.db'}")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def users(db):
    owner = User(github_id=10, login="Junqianz_Microsoft", copilot_auth_status="valid", copilot_subject_id=10)
    admin = User(github_id=20, login="reviewer")
    other = User(github_id=30, login="other")
    db.add_all([owner, admin, other])
    db.commit()
    return owner, admin, other


def test_approval_persists_resource_operation_and_audit(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")

    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert application.status == "approved"
    assert resource is not None
    assert resource.owner_user_id == owner.id
    assert resource.environment_name == "Junqianz_SandBox_Env"
    assert resource.azure_sandbox_id is None
    assert (resource.provisioning_status, resource.operation_type, resource.operation_stage) == (
        "awaiting_activation", None, None
    )
    assert resource.operation_id is None
    assert [event.action for event in db.scalars(select(AuditEntry).order_by(AuditEntry.created_at)).all()] == [
        "request_submitted", "approve"
    ]


def test_approval_keeps_decision_when_authorization_expires(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    owner.copilot_auth_status = "expired"
    db.commit()

    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert application.status == "approved"
    assert resource.provisioning_status == "awaiting_activation"
    assert resource.operation_type is None


def test_activation_is_owner_only_idempotent_and_can_be_cancelled_before_creation(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = application.resource
    assert resource is not None
    with pytest.raises(ForbiddenError):
        enqueue_activation(db, admin, resource.id)
    first = enqueue_activation(db, owner, resource.id)
    operation_id = first.operation_id
    assert operation_id
    assert enqueue_activation(db, owner, resource.id).operation_id == operation_id
    assert db.query(AuditEntry).filter_by(action="activation_requested").count() == 1
    cancel_activation(db, owner, resource.id)
    assert resource.provisioning_status == "awaiting_activation"
    assert resource.operation_type is None
    assert resource.azure_sandbox_id is None


def test_concurrent_activation_has_one_operation_and_one_audit(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    assert application.resource is not None
    resource_id, owner_id, engine = application.resource.id, owner.id, db.get_bind()
    barrier = Barrier(2)

    def activate():
        with Session(engine, expire_on_commit=False) as session:
            actor = session.get(User, owner_id)
            assert actor is not None
            barrier.wait(timeout=10)
            return enqueue_activation(session, actor, resource_id).operation_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        operations = list(pool.map(lambda _: activate(), range(2)))
    assert operations[0] and operations[0] == operations[1]
    with Session(engine) as session:
        assert session.query(AuditEntry).filter_by(action="activation_requested").count() == 1


def test_withdraw_is_owner_only_and_cannot_be_reviewed(db, users):
    owner, admin, other = users
    application = submit_request(db, owner, "development")
    with pytest.raises(ForbiddenError):
        withdraw_request(db, other, application.id)
    withdraw_request(db, owner, application.id)
    assert application.status == "withdrawn"
    with pytest.raises(ConflictError):
        decide_request(db, admin, application.id, "approve")
    assert db.scalars(select(SandboxResource)).all() == []


def test_resource_operations_require_owner_and_only_one_active_operation(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    resource.operation_type = None
    resource.operation_stage = None
    resource.operation_id = None
    resource.azure_sandbox_id = "sandbox-test"
    resource.provisioning_status = "completed"
    resource.lifecycle_status = "running"
    resource.readiness_status = "ready"
    db.commit()

    with pytest.raises(ForbiddenError):
        enqueue_resource_operation(db, admin, resource.id, "stop")
    enqueue_resource_operation(db, owner, resource.id, "stop")
    assert resource.lifecycle_status == "stopping"
    assert resource.readiness_status == "not_checked"
    assert resource.operation_type == "stop"
    with pytest.raises(ConflictError):
        enqueue_resource_operation(db, owner, resource.id, "stop")


@pytest.mark.parametrize("delivery_status", ["awaiting_reauthorization", "failed"])
def test_owner_can_stop_running_resource_after_authorization_or_initialization_failure(db, users, delivery_status):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert resource is not None
    resource.operation_type = None
    resource.azure_sandbox_id = "sandbox-test"
    resource.provisioning_status = delivery_status
    resource.lifecycle_status = "running"
    resource.failed_operation_type = "initialize"
    resource.user_error_message = "Initialization requires attention."
    owner.copilot_auth_status = "revoked"
    db.commit()

    enqueue_resource_operation(db, owner, resource.id, "stop")
    assert resource.lifecycle_status == "stopping"
    assert resource.operation_type == "stop"
    assert resource.failed_operation_type == "initialize"
    assert resource.user_error_message == "Initialization requires attention."


def test_owner_cannot_resume_with_expired_authorization(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert resource is not None
    resource.operation_type = None
    resource.azure_sandbox_id = "sandbox-test"
    resource.provisioning_status = "completed"
    resource.device_auth_status = "legacy"
    resource.lifecycle_status = "stopped"
    owner.copilot_auth_status = "expired"
    db.commit()

    with pytest.raises(ConflictError):
        enqueue_resource_operation(db, owner, resource.id, "resume")
    assert resource.operation_type is None


def test_uncertain_operation_cannot_be_stopped_or_retried(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert resource is not None
    resource.operation_type = None
    resource.azure_sandbox_id = "sandbox-test"
    resource.provisioning_status = "needs_reconciliation"
    resource.lifecycle_status = "running"
    resource.failed_operation_type = "initialize"
    db.commit()

    with pytest.raises(ConflictError):
        enqueue_resource_operation(db, owner, resource.id, "stop")
    with pytest.raises(ConflictError):
        retry_resource(db, admin, resource.id)
    with pytest.raises(ConflictError):
        refresh_resource_status(db, owner, resource.id)
    assert resource.operation_type is None


def test_status_refresh_requires_owner_or_admin_and_serializes_operations(db, users):
    owner, admin, other = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert resource is not None
    resource.operation_type = None
    resource.azure_sandbox_id = "sandbox-test"
    resource.provisioning_status = "completed"
    resource.lifecycle_status = "running"
    db.commit()
    with pytest.raises(ForbiddenError):
        refresh_resource_status(db, other, resource.id)
    refresh_resource_status(db, admin, resource.id, is_admin=True)
    assert resource.operation_type == "refresh"
    with pytest.raises(ConflictError):
        refresh_resource_status(db, owner, resource.id)


def test_manual_ready_requires_running_resource_and_is_audited(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    with pytest.raises(ConflictError):
        confirm_readiness(db, owner, resource.id)
    resource.operation_type = None
    resource.provisioning_status = "completed"
    resource.device_auth_status = "authorized"
    resource.lifecycle_status = "running"
    resource.readiness_status = "manual_verification_required"
    db.commit()

    confirm_readiness(db, owner, resource.id, "Connected with the Copilot client.")
    assert resource.readiness_status == "ready"
    assert resource.manual_readiness_by == owner.id
    assert resource.manual_readiness_at is not None
    assert db.scalar(select(AuditEntry).where(AuditEntry.action == "manual_readiness_confirmed")) is not None


def test_manual_ready_cannot_confirm_revoked_owner_authorization(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    assert resource is not None
    resource.operation_type = None
    resource.provisioning_status = "completed"
    resource.device_auth_status = "legacy"
    resource.lifecycle_status = "running"
    resource.readiness_status = "manual_verification_required"
    owner.copilot_auth_status = "revoked"
    db.commit()
    with pytest.raises(ConflictError):
        confirm_readiness(db, admin, resource.id, is_admin=True)
    assert resource.readiness_status == "manual_verification_required"


def test_ambiguous_creation_cannot_be_retried_without_reconciliation(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    decide_request(db, admin, application.id, "approve")
    resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == application.id))
    resource.provisioning_status = "needs_reconciliation"
    resource.operation_type = None
    db.commit()

    with pytest.raises(ConflictError):
        retry_resource(db, admin, resource.id)
    assert resource.azure_sandbox_id is None
    assert resource.operation_type is None


def test_concurrent_reviews_produce_one_resource_and_decision(db, users):
    owner, admin, _ = users
    application = submit_request(db, owner, "development")
    engine = db.get_bind()
    application_id, admin_id = application.id, admin.id
    barrier = Barrier(2)

    def review():
        with Session(engine, expire_on_commit=False) as session:
            actor = session.get(User, admin_id)
            assert actor is not None
            barrier.wait(timeout=10)
            try:
                decide_request(session, actor, application_id, "approve")
                return "approved"
            except ConflictError:
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: review(), range(2)))

    assert sorted(outcomes) == ["approved", "conflict"]
    db.expire_all()
    assert db.get(SandboxRequest, application_id).status == "approved"
    assert len(db.scalars(select(SandboxResource)).all()) == 1
    assert len(db.scalars(select(AuditEntry).where(AuditEntry.action == "approve")).all()) == 1
