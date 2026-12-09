"""Owner-only binding records; deleting a record never touches the bridge."""

import hashlib
import json
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import SandboxResource, WechatBinding, WechatInstance, WechatLoginAttempt, utcnow
from .service import ServiceError, audit, is_valid_environment_name
from .wechat_codes import aware
from .wechat_runtime import runtime_assets

ACTIVE_STAGES = ("queued", "preflight", "setup_dispatched", "setup_wait", "start_dispatched", "awaiting_scan", "reconciling")


class WechatError(ServiceError):
    def __init__(self, code: str, status: int = 409):
        self.code = code
        self.status = status
        super().__init__(code)


def initialized(resource: SandboxResource) -> bool:
    return bool(resource.application and resource.application.sandbox_type == "copilot" and resource.copilot_initialized_at)


def binding_count(session: Session, resource_id: str) -> int:
    return len(session.scalars(select(WechatBinding.id).where(WechatBinding.resource_id == resource_id)).all())


def add_block_reason(resource: SandboxResource, count: int, available: bool) -> str | None:
    if not available:
        return "wechat_add_unavailable"
    if not initialized(resource):
        return "activation_required"
    if count:
        return "binding_limit_reached"
    if resource.operation_type is not None:
        return "resource_busy"
    if resource.provisioning_status not in ("completed", "awaiting_reauthorization") or not resource.azure_sandbox_id:
        return "activation_required"
    if resource.lifecycle_status in ("stopped", "stopping", "resuming"):
        return "sandbox_resume_required"
    if resource.lifecycle_status != "running":
        return "sandbox_state_unknown"
    return None


def instance_result(item: WechatInstance) -> dict:
    return {
        "binding_id": item.id, "instance_id": item.id, "operation_id": item.remote_operation_id,
        "state": item.stage, "outcome": "removed" if item.detached_at else "accepted",
        "attempt_id": item.current_attempt_id,
    }


def login_capabilities(session: Session, resource: SandboxResource, item: WechatInstance, available: bool) -> dict:
    attempt = session.get(WechatLoginAttempt, item.current_attempt_id) if item.current_attempt_id else None
    compatible = bool(attempt and attempt.instance_id == item.id and attempt.release_id == runtime_assets()[2])
    return {
        "attempt_id": item.current_attempt_id,
        "can_retry_login": compatible and can_retry_login(resource, item, attempt, available),
        "can_reconcile": compatible,
    }


def can_retry_login(resource, item, attempt, available):
    return bool(
        attempt and attempt.instance_id == item.id and attempt.stage == "expired" and attempt.retryable_timeout
        and item.stage == "expired" and item.login_status == "expired" and item.process_status == "exited"
        and item.last_error_code == "login_timeout" and not item.login_confirmed_at and not item.detached_at
        and not item.resource_step_operation_id and not item.lease_owner
        and item.azure_sandbox_id == resource.azure_sandbox_id and not add_block_reason(resource, 0, available)
    )


def serialize_instance(item: WechatInstance, capabilities: dict) -> dict:
    deadline = item.reconcile_deadline if item.stage == "reconciling" else item.onboarding_deadline
    result = {
        "id": item.id, "instance_name": item.instance_name, "runtime_instance": item.runtime_instance,
        "stage": item.stage, "login_status": item.login_status, "process_status": item.process_status,
        "last_error_code": item.last_error_code, "outcome_status": item.outcome_status,
        "status_deadline": aware(deadline).isoformat() if deadline else None,
        "qr_generation": item.qr_generation,
        **capabilities,
    }
    for field in ("created_at", "last_observed_at", "login_confirmed_at", "login_deadline"):
        value = getattr(item, field)
        result[field] = aware(value).isoformat() if value else None
    return result


def find_instance(session: Session, resource_id: str, binding_id: str, *, present: bool = True) -> WechatInstance:
    item = session.scalar(select(WechatInstance).where(
        WechatInstance.resource_id == resource_id, WechatInstance.id == binding_id,
    ))
    if item is None or (present and session.get(WechatBinding, binding_id) is None):
        raise WechatError("not_found", 404)
    return item


def canonical_uuid(value, error_code):
    try:
        key = str(UUID(value))
        if value.lower() != key:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise WechatError(error_code, 400) from None
    return key


def queue_attempt(session, item, now, *, attempt_id, previous=None, retry_key=None, release_id):
    deadline = now + timedelta(minutes=16)
    attempt = WechatLoginAttempt(
        id=attempt_id, instance_id=item.id, previous_attempt_id=previous, retry_key=retry_key,
        release_id=release_id, stage="queued", created_at=now, onboarding_deadline=deadline,
    )
    session.add(attempt)
    item.current_attempt_id = attempt.id
    item.runtime_release_id = release_id
    item.onboarding_deadline = deadline
    item.stage = "queued"
    item.outcome_status = "accepted"
    item.login_status = "not_started"
    item.process_status = "not_observed"
    item.last_observed_at = item.last_error_code = item.login_deadline = item.reconcile_deadline = None
    item.qr_ciphertext = item.qr_valid_until = None
    item.qr_generation = 0
    item.next_attempt_at = now
    return attempt


def create_binding(session: Session, resource: SandboxResource, actor_id: int, body: dict,
                   create_key: str, *, available: bool) -> WechatInstance:
    if not isinstance(body, dict) or set(body) != {"instance_name", "risk_acknowledged", "risk_notice_version"}:
        raise WechatError("confirmation_required", 400)
    if body["risk_acknowledged"] is not True or body["risk_notice_version"] != "wechat-v1":
        raise WechatError("confirmation_required", 400)
    name = body["instance_name"]
    if not isinstance(name, str) or not is_valid_environment_name(name):
        raise WechatError("invalid_instance_name", 400)
    key = canonical_uuid(create_key, "invalid_idempotency_key")
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    rid = resource.id
    resource = session.scalar(select(SandboxResource).where(SandboxResource.id == rid).with_for_update()
                              .execution_options(populate_existing=True))
    if resource is None or resource.owner_user_id != actor_id:
        raise WechatError("not_found", 404)
    reason = add_block_reason(resource, binding_count(session, rid), available)
    if reason is None and session.scalar(select(WechatInstance.id).where(
        WechatInstance.resource_id == rid, WechatInstance.name_key == name.lower(),
    )):
        reason = "instance_name_reserved"
    # A concurrent commit observed by the slot/name checks can be a replay of this request.
    prior = session.scalar(select(WechatInstance).where(
        WechatInstance.resource_id == rid, WechatInstance.create_key == key,
    ))
    if prior:
        if prior.request_digest != digest:
            raise WechatError("idempotency_conflict")
        return prior
    if reason:
        raise WechatError(reason, 503 if reason == "wechat_add_unavailable" else 409)
    now = utcnow()
    iid = str(uuid4())
    item = WechatInstance(
        id=iid, resource_id=rid, azure_sandbox_id=resource.azure_sandbox_id, created_by=actor_id,
        instance_name=name, name_key=name.lower(), runtime_instance="wc" + uuid4().hex,
        create_key=key, request_digest=digest, remote_operation_id=str(uuid4()),
        onboarding_deadline=now + timedelta(minutes=16), next_attempt_at=now,
    )
    session.add(item)
    try:
        session.flush()
        queue_attempt(session, item, now, attempt_id=item.remote_operation_id, release_id=runtime_assets()[2])
        session.add(WechatBinding(id=iid, instance_id=iid, resource_id=rid, slot=1))
        audit(session, actor_id, "resource", rid, "wechat_binding_queued", request_id=resource.request_id)
        session.commit()
    except IntegrityError:
        session.rollback()
        prior = session.scalar(select(WechatInstance).where(
            WechatInstance.resource_id == rid, WechatInstance.create_key == key,
        ))
        if prior:
            if prior.request_digest != digest:
                raise WechatError("idempotency_conflict") from None
            return prior
        if binding_count(session, rid):
            raise WechatError("binding_limit_reached") from None
        raise WechatError("instance_name_reserved") from None
    return item


def retry_login(session, resource, binding_id, actor_id, body, request_key, *, available):
    if not isinstance(body, dict) or set(body) != {"expected_attempt_id"}:
        raise WechatError("invalid_attempt_id", 400)
    expected = canonical_uuid(body["expected_attempt_id"], "invalid_attempt_id")
    key = canonical_uuid(request_key, "invalid_idempotency_key")
    resource = session.scalar(select(SandboxResource).where(SandboxResource.id == resource.id)
                              .with_for_update().execution_options(populate_existing=True))
    if resource is None or resource.owner_user_id != actor_id:
        raise WechatError("not_found", 404)
    item = session.scalar(select(WechatInstance).join(WechatBinding, WechatBinding.instance_id == WechatInstance.id)
                          .where(WechatInstance.id == binding_id, WechatInstance.resource_id == resource.id)
                          .with_for_update().execution_options(populate_existing=True))
    if item is None:
        raise WechatError("not_found", 404)
    existing = session.scalar(select(WechatLoginAttempt).where(
        WechatLoginAttempt.instance_id == item.id, WechatLoginAttempt.retry_key == key).with_for_update())
    if existing:
        if existing.previous_attempt_id != expected:
            raise WechatError("idempotency_conflict")
        return existing
    if item.current_attempt_id != expected:
        raise WechatError("wechat_attempt_changed")
    attempt = session.scalar(select(WechatLoginAttempt).where(WechatLoginAttempt.id == expected).with_for_update())
    release_id = runtime_assets()[2]
    if not can_retry_login(resource, item, attempt, available) or attempt.release_id != release_id:
        raise WechatError("wechat_retry_unavailable")
    item.task_generation += 1
    result = queue_attempt(session, item, utcnow(), attempt_id=str(uuid4()), previous=expected,
                           retry_key=key, release_id=release_id)
    audit(session, actor_id, "resource", resource.id, "wechat_login_retry_queued", request_id=resource.request_id)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        current = find_instance(session, resource.id, binding_id)
        existing = session.scalar(select(WechatLoginAttempt).where(
            WechatLoginAttempt.instance_id == current.id, WechatLoginAttempt.retry_key == key))
        if existing and existing.previous_attempt_id == expected:
            return existing
        if existing:
            raise WechatError("idempotency_conflict") from None
        if current.current_attempt_id != expected:
            raise WechatError("wechat_attempt_changed") from None
        raise
    return result


def remove_binding(session: Session, resource: SandboxResource, binding_id: str, actor_id: int, body: dict) -> dict:
    if (not isinstance(body, dict) or set(body) != {"confirm_record_only", "risk_notice_version"}
            or body["confirm_record_only"] is not True or body["risk_notice_version"] != "wechat-remove-v1"):
        raise WechatError("confirmation_required", 400)
    session.scalar(select(SandboxResource).where(SandboxResource.id == resource.id).with_for_update())
    item = find_instance(session, resource.id, binding_id, present=False)
    binding = session.get(WechatBinding, binding_id)
    if binding:
        session.delete(binding)
        item.detached_at = utcnow()
        item.detached_by = actor_id
        item.qr_ciphertext = None
        item.qr_valid_until = None
        if item.stage in ("queued", "preflight", "setup_dispatched", "setup_wait") and item.resource_step_operation_id is None:
            item.stage = "abandoned"
            item.next_attempt_at = None
            if item.current_attempt_id:
                session.get(WechatLoginAttempt, item.current_attempt_id).stage = item.stage
        audit(session, actor_id, "resource", resource.id, "wechat_record_removed", request_id=resource.request_id)
        session.commit()
    return {"outcome": "record_removed", "bridge_revoked": False, "name_reusable": False}


def reconcile_binding(session: Session, resource: SandboxResource, binding_id: str) -> None:
    resource = session.scalar(select(SandboxResource).where(SandboxResource.id == resource.id)
                              .with_for_update().execution_options(populate_existing=True))
    item = find_instance(session, resource.id, binding_id)
    if item.current_attempt_id is None:
        raise WechatError("wechat_legacy_unverifiable")
    attempt = session.get(WechatLoginAttempt, item.current_attempt_id)
    if attempt is None or attempt.instance_id != item.id or attempt.release_id != runtime_assets()[2]:
        raise WechatError("wechat_release_unavailable")
    if resource.lifecycle_status != "running":
        raise WechatError("sandbox_resume_required" if resource.lifecycle_status == "stopped" else "sandbox_state_unknown")
    if resource.operation_type or item.stage in ACTIVE_STAGES:
        raise WechatError("resource_busy")
    if item.lease_expires_at and aware(item.lease_expires_at) > utcnow():
        raise WechatError("resource_busy")
    item.stage = "reconciling"
    item.reconcile_deadline = utcnow() + timedelta(minutes=1)
    item.next_attempt_at = utcnow()
    item.task_generation += 1
    item.qr_ciphertext = None
    item.qr_valid_until = None
    attempt.stage = item.stage
    session.commit()
