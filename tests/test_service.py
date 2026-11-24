import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.models import AuditEntry, Base, SandboxRequest, User
from backend.service import (
    ConflictError,
    ForbiddenError,
    ServiceError,
    decide_request,
    default_environment_name,
    propose_environment_name,
    submit_request,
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
