from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.models import AuditEntry, Base, SandboxRequest, SandboxResource, User
from backend.service import (
    ConflictError,
    ForbiddenError,
    ServiceError,
    decide_request,
    default_environment_name,
    propose_environment_name,
    submit_request,
    admin_resource_projection,
    has_resource_authorization,
    resource_authorization_is_valid,
    sandbox_creation_status,
    reserve_pat_update,
    finish_pat_update_submission,
)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def users(db):
    owner = User(github_id=100, login="JunQianz_Microsoft", copilot_authorized=True)
    admin = User(github_id=200, login="reviewer", copilot_authorized=False)
    db.add_all([owner, admin])
    db.commit()
    return owner, admin


def test_emu_and_personal_default_names():
    assert default_environment_name("JunQianz_Microsoft") == "JunQianz_SandBox_Env"
    assert default_environment_name("DevOps-zhuang") == "DevOps-zhuang_SandBox_Env"
    with pytest.raises(ServiceError):
        default_environment_name("_microsoft")


def test_unverified_authorization_does_not_block_request(db, users):
    owner, _ = users
    owner.copilot_authorized = False
    db.commit()
    request = submit_request(db, owner, "development")
    assert request.status == "pending"


def test_pat_update_cas_excludes_stale_completions_and_preserves_history(db, users):
    owner, admin = users
    application = submit_request(db, owner, "renewal")
    decide_request(db, admin, application.id, "approve")
    resource = application.resource
    resource.azure_sandbox_id = "original"
    resource.pat_credential_name = "original-credential"
    resource.pat_activated_at = datetime.now(timezone.utc)
    resource.provisioning_status = "completed"
    resource.device_auth_status = "expired"
    resource.lifecycle_status = "stopped"
    db.commit()
    first = reserve_pat_update(db, owner, resource.id).operation_id
    with pytest.raises(ConflictError):
        reserve_pat_update(db, owner, resource.id)
    with pytest.raises(ForbiddenError):
        reserve_pat_update(db, admin, resource.id)
    finish_pat_update_submission(db, resource.id, first, outcome="failed")
    db.expire_all()
    second = reserve_pat_update(db, owner, resource.id).operation_id
    with pytest.raises(ConflictError):
        finish_pat_update_submission(db, resource.id, first, outcome="accepted")
    db.refresh(resource)
    assert resource.operation_id == second and resource.pat_update_status == "submitting"
    assert resource.pat_activated_at is not None and resource.azure_sandbox_id == "original"
    assert resource.pat_credential_name == "original-credential" and resource.lifecycle_status == "stopped"


@pytest.mark.parametrize("authorized", [True, False])
def test_approval_never_queues_delivery(db, users, authorized):
    owner, admin = users
    owner.copilot_authorized = authorized
    db.commit()
    request = submit_request(db, owner, "development")
    decide_request(db, admin, request.id, "approve")
    assert request.status == "approved"
    assert request.delivery_status == "awaiting_activation"
    assert request.resource.device_auth_status == "not_started"
    assert request.resource.azure_sandbox_id is None
    assert request.resource.operation_type is None
    assert request.resource.operation_id is None


def test_multiple_pending_requests_are_allowed(db, users):
    owner, _ = users
    first = submit_request(db, owner, "first")
    second = submit_request(db, owner, "second")
    assert first.id != second.id
    assert first.status == second.status == "pending"


def test_approval_names_and_audit_do_not_claim_cloud_success(db, users):
    owner, admin = users
    first = submit_request(db, owner, "first")
    second = submit_request(db, owner, "second")
    decide_request(db, admin, first.id, "approve")
    assert first.environment_name == "JunQianz_SandBox_Env"
    assert first.delivery_status == "awaiting_activation"
    assert first.resource is not None
    assert first.resource.readiness_status == "not_checked"
    assert propose_environment_name(db, owner.login) == "JunQianz_SandBox_Env-2"
    decide_request(db, admin, second.id, "approve")
    assert second.environment_name == "JunQianz_SandBox_Env-2"
    assert len(db.scalars(select(AuditEntry).where(AuditEntry.action == "approve")).all()) == 2


def test_duplicate_name_and_repeated_review_are_rejected(db, users):
    owner, admin = users
    first = submit_request(db, owner, "first")
    second = submit_request(db, owner, "second")
    decide_request(db, admin, first.id, "approve", environment_name="custom")
    with pytest.raises(ConflictError):
        decide_request(db, admin, second.id, "approve", environment_name="custom")
    assert db.get(SandboxRequest, second.id).status == "pending"
    with pytest.raises(ConflictError):
        decide_request(db, admin, first.id, "reject", reason="late")
    assert len(db.scalars(select(AuditEntry).where(AuditEntry.action == "approve")).all()) == 1


def test_suggested_name_avoids_case_insensitive_collisions(db, users):
    owner, admin = users
    first = submit_request(db, owner, "first")
    decide_request(db, admin, first.id, "approve", environment_name="junqianz_SandBox_Env")
    assert propose_environment_name(db, owner.login) == "JunQianz_SandBox_Env-2"


def test_rejection_requires_reason_and_records_it(db, users):
    owner, admin = users
    request = submit_request(db, owner, "research")
    with pytest.raises(ServiceError):
        decide_request(db, admin, request.id, "reject")
    decide_request(db, admin, request.id, "reject", reason="  policy  ")
    audit = db.scalar(select(AuditEntry).where(AuditEntry.action == "reject"))
    assert request.status == "rejected"
    assert audit.reason == "policy"


def test_authorization_expired_after_submission_is_not_marked_ready(db, users):
    owner, admin = users
    request = submit_request(db, owner, "testing")
    owner.copilot_authorized = False
    db.commit()
    decide_request(db, admin, request.id, "approve")
    assert request.status == "approved"
    assert request.delivery_status == "awaiting_activation"
    assert request.resource.device_auth_status == "not_started"


@pytest.mark.parametrize("device,expiry,subject,expected", [
    ("legacy", -1, 100, False), ("legacy", 0, 100, False), ("legacy", 1, 100, True),
    ("legacy", None, 100, True), ("legacy", 1, 999, False),
    ("authorized", -1, 999, True), ("pat_ready", -1, 999, True),
    ("failed", 1, 100, False),
])
def test_admin_projection_uses_same_authorization_time_without_writes(db, users, device, expiry, subject, expected, monkeypatch):
    owner, _ = users
    now = datetime(2026, 11, 26, 4, 0, tzinfo=timezone.utc)
    owner.copilot_subject_id = subject
    owner.copilot_token_expires_at = None if expiry is None else now + timedelta(seconds=expiry)
    application = submit_request(db, owner, "query projection")
    resource = SandboxResource(
        request_id=application.id, owner_user_id=owner.id, environment_name="projection_env",
        device_auth_status=device, provisioning_status="completed", readiness_status="ready", lifecycle_status="running",
    )
    db.add(resource)
    db.commit()
    before = (resource.provisioning_status, resource.readiness_status, resource.operation_type, resource.updated_at)
    monkeypatch.setattr("backend.service.utcnow", lambda: pytest.fail("Query must use its captured time"))
    assert has_resource_authorization(resource, now) is expected
    assert db.scalar(select(resource_authorization_is_valid(now)).where(SandboxResource.id == resource.id)) is expected
    projection = admin_resource_projection(now)
    row = db.execute(select(*projection.values()).select_from(SandboxResource).outerjoin(
        SandboxRequest, SandboxRequest.id == SandboxResource.request_id
    ).where(SandboxResource.id == resource.id)).one()
    assert tuple(row) == (
        "completed" if expected else "awaiting_reauthorization", "running",
        "ready" if expected else "not_ready", "copilot",
    )
    assert not db.dirty
    assert before == (resource.provisioning_status, resource.readiness_status, resource.operation_type, resource.updated_at)


@pytest.mark.parametrize("values,expected", [
    ({}, "not_created"),
    ({"azure_sandbox_id": "   ", "reconciliation_candidate_id": "candidate"}, "not_created"),
    ({"provisioning_status": "needs_reconciliation", "failed_operation_type": "create"}, "unknown"),
    ({"operation_type": "reconcile_create"}, "unknown"),
    ({"operation_type": "create"}, "creating"),
    ({"operation_type": "activate", "operation_stage": "queued"}, "creating"),
    ({"operation_type": "activate", "operation_stage": "create_in_flight"}, "creating"),
    ({"provisioning_status": "needs_reconciliation", "failed_operation_type": "activate",
      "operation_stage": "pat_credential_in_flight"}, "not_created"),
    ({"azure_sandbox_id": "azure-id", "provisioning_status": "failed", "failed_operation_type": "initialize"}, "created"),
    ({"azure_sandbox_id": "azure-id", "lifecycle_status": "deleted"}, "deleted"),
])
def test_admin_creation_hint_does_not_confuse_credentials_or_candidate_with_creation(values, expected):
    resource = SandboxResource(**values)
    assert sandbox_creation_status(resource) == expected
    assert sandbox_creation_status(None) == "not_applicable"
