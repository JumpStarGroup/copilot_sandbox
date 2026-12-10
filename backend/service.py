import re
from datetime import timedelta, timezone

from sqlalchemy import LargeBinary, and_, case, cast, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import AuditEntry, SandboxRequest, SandboxResource, User, new_uuid, utcnow


class ServiceError(ValueError):
    pass


class ConflictError(ServiceError):
    pass


class ForbiddenError(ServiceError):
    pass


class NotFoundError(ServiceError):
    pass


def is_valid_environment_name(name: str) -> bool:
    return len(name) <= 100 and re.fullmatch(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*", name) is not None


def default_environment_name(login: str) -> str:
    base = login.split("_", 1)[0]
    if not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", base):
        raise ServiceError("GitHub login cannot be used to derive an environment name.")
    return f"{base}_SandBox_Env"


def propose_environment_name(session: Session, login: str) -> str:
    base = default_environment_name(login)
    name = base
    suffix = 2
    while session.scalar(select(SandboxRequest.id).where(func.lower(SandboxRequest.environment_name) == name.lower())) is not None:
        name = f"{base}-{suffix}"
        suffix += 1
    return name


def has_valid_authorization(user: User, now=None) -> bool:
    if not user.copilot_authorized:
        return False
    expires_at = user.copilot_token_expires_at
    if expires_at is None:
        return True
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > (now if now is not None else utcnow())


def owner_authorization_is_valid(now=None):
    return exists().where(
        User.id == SandboxResource.owner_user_id,
        User.copilot_auth_status == "valid",
        User.copilot_subject_id == User.github_id,
        or_(User.copilot_token_expires_at.is_(None), User.copilot_token_expires_at > (now if now is not None else utcnow())),
    ).correlate(SandboxResource)


def resource_authorization_is_valid(now=None):
    return or_(
        SandboxResource.device_auth_status.in_(("authorized", "pat_ready")),
        and_(SandboxResource.device_auth_status == "legacy", owner_authorization_is_valid(now)),
    )


def has_resource_authorization(resource: SandboxResource, now=None) -> bool:
    if resource.device_auth_status == "legacy":
        return has_valid_authorization(resource.owner, now)
    return resource.device_auth_status in ("authorized", "pat_ready")


# Query order is independent of translated labels and is not a state machine.
ADMIN_STATUS_ORDER = {
    "status": ("pending", "approved", "rejected", "withdrawn"),
    "sandbox_type": ("copilot", "vscode"),
    "provisioning_status": (
        "awaiting_activation", "awaiting_delivery", "queued", "creating", "initializing",
        "awaiting_reauthorization", "needs_reconciliation", "failed", "completed",
    ),
    "lifecycle_status": ("starting", "running", "stopping", "stopped", "resuming", "disabled", "deleting", "deleted"),
    "readiness_status": ("not_checked", "not_ready", "manual_verification_required", "ready"),
}


def admin_status_bucket(expression, field):
    # Do not let MySQL's default case-insensitive collation recognize malformed codes.
    return case((cast(expression, LargeBinary).in_([value.encode("ascii") for value in ADMIN_STATUS_ORDER[field]]),
                 expression), else_="unknown")


def nonblank_query_value(expression):
    # SQL TRIM alone ignores tabs/newlines and Unicode whitespace on both supported databases.
    stripped = expression
    for character in "\t\n\v\f\r\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000":
        stripped = func.replace(stripped, character, "")
    return and_(expression.is_not(None), func.length(func.trim(stripped)) > 0)


def admin_resource_projection(now):
    valid = resource_authorization_is_valid(now)
    delivery = case(
        (and_(cast(SandboxResource.provisioning_status, LargeBinary) == b"completed", ~valid), "awaiting_reauthorization"),
        else_=SandboxResource.provisioning_status,
    )
    readiness = case((valid, SandboxResource.readiness_status), else_="not_ready")
    return {
        "provisioning_status": admin_status_bucket(delivery, "provisioning_status"),
        "lifecycle_status": admin_status_bucket(SandboxResource.lifecycle_status, "lifecycle_status"),
        "readiness_status": admin_status_bucket(readiness, "readiness_status"),
        "sandbox_type": admin_status_bucket(SandboxRequest.sandbox_type, "sandbox_type"),
    }


def sandbox_creation_status(resource):
    if resource is None:
        return "not_applicable"
    if resource.azure_sandbox_id and resource.azure_sandbox_id.strip():
        return "deleted" if resource.lifecycle_status == "deleted" else "created"
    if (
        resource.operation_type == "reconcile_create"
        or (resource.provisioning_status == "needs_reconciliation" and resource.failed_operation_type == "create")
    ):
        return "unknown"
    if resource.operation_type == "create" or (
        resource.operation_type == "activate" and resource.operation_stage in ("queued", "create_in_flight")
    ):
        return "creating"
    return "not_created"


def audit(
    session: Session,
    actor_id: int | None,
    target_type: str,
    target_id: str | int,
    action: str,
    reason: str = "",
    request_id: int | None = None,
) -> None:
    session.add(
        AuditEntry(
            actor_id=actor_id,
            request_id=request_id,
            target_type=target_type,
            target_id=str(target_id),
            action=action,
            reason=reason,
        )
    )


def submit_request(session: Session, user: User, purpose: str) -> SandboxRequest:
    purpose = purpose.strip()
    if not purpose or len(purpose) > 4000:
        raise ServiceError("Purpose must contain 1 to 4000 characters.")
    application = SandboxRequest(user_id=user.id, purpose=purpose)
    session.add(application)
    session.flush()
    audit(session, user.id, "request", application.id, "request_submitted", request_id=application.id)
    session.commit()
    return application


def decide_request(
    session: Session,
    actor: User,
    request_id: int,
    decision: str,
    reason: str = "",
    environment_name: str | None = None,
) -> SandboxRequest:
    if decision not in ("approve", "reject"):
        raise ServiceError("Invalid decision.")
    reason = reason.strip()
    if len(reason) > 4000:
        raise ServiceError("Reason is too long.")
    if decision == "reject" and not reason:
        raise ServiceError("A rejection reason is required.")
    if environment_name is not None and not environment_name.strip():
        environment_name = None

    for attempt in range(3):
        application = session.get(SandboxRequest, request_id)
        if application is None:
            raise NotFoundError("Request not found.")
        if application.status != "pending":
            raise ConflictError("Request has already been reviewed or withdrawn.")

        name = None
        if decision == "approve":
            name = (environment_name or propose_environment_name(session, application.owner.login)).strip()
            if not is_valid_environment_name(name):
                raise ServiceError("Environment name must contain letters, digits, hyphens and underscores.")
            if session.scalar(select(SandboxRequest.id).where(func.lower(SandboxRequest.environment_name) == name.lower())) is not None:
                raise ConflictError("Environment name is already in use.")

        try:
            result = session.execute(
                update(SandboxRequest)
                .where(SandboxRequest.id == request_id, SandboxRequest.status == "pending")
                .values(
                    status="approved" if decision == "approve" else "rejected",
                    environment_name=name,
                    decided_by=actor.id,
                    decided_at=utcnow(),
                    decision_reason=reason,
                    updated_at=utcnow(),
                )
            )
            if result.rowcount != 1:
                session.rollback()
                raise ConflictError("Request has already been reviewed or withdrawn.")

            if decision == "approve":
                resource = SandboxResource(
                    request_id=application.id,
                    owner_user_id=application.user_id,
                    environment_name=name,
                    provisioning_status="awaiting_activation",
                    device_auth_status="not_started",
                )
                session.add(resource)
            audit(session, actor.id, "request", application.id, decision, reason, application.id)
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            if decision == "approve" and environment_name is None and attempt < 2:
                continue
            raise ConflictError("Environment name is already in use or the request was reviewed.") from exc
        session.refresh(application)
        return application
    raise ConflictError("Unable to reserve an environment name.")


def withdraw_request(session: Session, actor: User, request_id: int) -> SandboxRequest:
    application = session.get(SandboxRequest, request_id)
    if application is None:
        raise NotFoundError("Request not found.")
    if application.user_id != actor.id:
        raise ForbiddenError("Only the request owner can withdraw it.")
    result = session.execute(
        update(SandboxRequest)
        .where(SandboxRequest.id == request_id, SandboxRequest.status == "pending")
        .values(status="withdrawn", updated_at=utcnow())
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("Only a pending request can be withdrawn.")
    audit(session, actor.id, "request", application.id, "request_withdrawn", request_id=application.id)
    session.commit()
    session.refresh(application)
    return application


def _resource(session: Session, resource_id: str) -> SandboxResource:
    resource = session.get(SandboxResource, resource_id)
    if resource is None:
        raise NotFoundError("Resource not found.")
    return resource


def reserve_pat_activation(session: Session, actor: User, resource_id: str) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id:
        raise ForbiddenError("Only the resource owner can activate it.")
    if (
        resource.azure_sandbox_id is not None
        or resource.operation_type is not None
        or resource.device_auth_status == "legacy"
        or resource.provisioning_status not in ("awaiting_activation", "awaiting_delivery", "failed")
    ):
        raise ConflictError("The resource is not available for PAT activation.")
    operation_id = new_uuid()
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.owner_user_id == actor.id,
            SandboxResource.azure_sandbox_id.is_(None),
            SandboxResource.operation_type.is_(None),
            SandboxResource.provisioning_status == resource.provisioning_status,
            SandboxResource.device_auth_status == resource.device_auth_status,
        )
        .values(
            provisioning_status="initializing",
            operation_stage="pat_credential_in_flight",
            operation_id=operation_id,
            pat_credential_name=f"copilot-poc-{operation_id.replace('-', '')}",
            device_auth_status="pat_pending",
            readiness_status="not_ready",
            last_error_code=None,
            user_error_message=None,
            updated_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The resource operation has changed.")
    audit(session, actor.id, "resource", resource_id, "pat_credential_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def has_pat_update_history(resource: SandboxResource) -> bool:
    return bool(
        resource.pat_activated_at and resource.azure_sandbox_id and resource.azure_sandbox_id.strip()
        and resource.pat_credential_name and resource.device_auth_status != "legacy"
        and resource.lifecycle_status != "deleted"
    )


def reserve_pat_update(session: Session, actor: User, resource_id: str) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id:
        raise ForbiddenError("Only the resource owner can update its PAT.")
    if (
        not has_pat_update_history(resource) or resource.operation_type is not None
        or resource.provisioning_status == "needs_reconciliation" or resource.pat_update_status == "unknown"
    ):
        raise ConflictError("The resource is not available for a PAT update.")
    if session.scalar(select(SandboxResource.id).where(
        SandboxResource.id != resource.id, SandboxResource.pat_credential_name == resource.pat_credential_name,
    ).limit(1)) is not None:
        raise ConflictError("The credential reference is shared; an administrator must review it.")
    now = utcnow()
    result = session.execute(update(SandboxResource).where(
        SandboxResource.id == resource.id, SandboxResource.owner_user_id == actor.id,
        SandboxResource.operation_type.is_(None), SandboxResource.pat_activated_at.is_not(None),
        SandboxResource.azure_sandbox_id == resource.azure_sandbox_id,
        SandboxResource.pat_credential_name == resource.pat_credential_name,
        SandboxResource.provisioning_status == resource.provisioning_status,
        SandboxResource.lifecycle_status == resource.lifecycle_status,
        SandboxResource.pat_update_status != "unknown",
    ).values(
        operation_type="update_pat", operation_stage="pat_update_credential_in_flight", operation_id=new_uuid(),
        next_attempt_at=now + timedelta(minutes=10), attempt_count=0, lease_owner=None, lease_expires_at=None,
        pat_update_status="submitting", pat_verification_status="not_run", pat_verified_at=None, pat_updated_at=None,
        readiness_status="not_ready", manual_readiness_at=None, manual_readiness_by=None,
        failed_operation_type=None, last_error_code=None, user_error_message=None, diagnostic_details=None,
        updated_at=now,
    ).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The resource operation has changed.")
    audit(session, actor.id, "resource", resource_id, "pat_update_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def finish_pat_update_submission(session: Session, resource_id: str, operation_id: str, *, outcome: str) -> None:
    if outcome not in ("accepted", "failed", "unknown"):
        raise ValueError("Invalid PAT update outcome.")
    accepted = outcome == "accepted"
    resource = _resource(session, resource_id)
    result = session.execute(update(SandboxResource).where(
        SandboxResource.id == resource_id, SandboxResource.operation_id == operation_id,
        SandboxResource.operation_type == "update_pat",
        SandboxResource.operation_stage == "pat_update_credential_in_flight",
    ).values(
        operation_type="update_pat" if accepted else None,
        operation_stage="pat_update_credential_check" if accepted else (
            "reconciliation_required" if outcome == "unknown" else "failed"
        ),
        pat_update_status="submitting" if accepted else outcome,
        provisioning_status="needs_reconciliation" if outcome == "unknown" else resource.provisioning_status,
        failed_operation_type=None if accepted else "update_pat",
        next_attempt_at=utcnow() if accepted else None,
        last_error_code=None if accepted else (
            "credential_outcome_unknown" if outcome == "unknown" else "pat_update_failed"
        ),
        user_error_message=None if accepted else (
            "Credential update outcome is unknown; administrator review is required."
            if outcome == "unknown" else "The credential could not be updated or its binding could not be verified."
        ),
        updated_at=utcnow(),
    ).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The PAT update operation has changed; reconcile its outcome.")
    audit(session, None, "resource", resource_id, f"pat_update_{outcome}", request_id=resource.request_id)
    session.commit()


def finish_pat_submission(session: Session, resource_id: str, operation_id: str, *, outcome: str) -> None:
    if outcome not in ("accepted", "failed", "unknown"):
        raise ValueError("Invalid credential submission outcome.")
    values = {
        "updated_at": utcnow(),
        "operation_stage": "pat_credential_check" if outcome == "accepted" else "failed",
        "operation_type": "activate" if outcome == "accepted" else None,
        "provisioning_status": "initializing" if outcome == "accepted" else (
            "needs_reconciliation" if outcome == "unknown" else "failed"
        ),
        "device_auth_status": "pat_pending" if outcome == "accepted" else "failed",
        "next_attempt_at": utcnow() if outcome == "accepted" else None,
        "last_error_code": None if outcome == "accepted" else (
            "operation_outcome_unknown" if outcome == "unknown" else "pat_credential_failed"
        ),
        "user_error_message": None if outcome == "accepted" else (
            "Credential outcome is unknown; an administrator must reconcile it."
            if outcome == "unknown" else "Azure credential creation failed."
        ),
    }
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.operation_id == operation_id,
            SandboxResource.operation_stage == "pat_credential_in_flight",
            SandboxResource.operation_type.is_(None),
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The credential operation has changed; reconcile its outcome.")
    session.commit()


def enqueue_activation(session: Session, actor: User, resource_id: str) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id:
        raise ForbiddenError("Only the resource owner can activate it.")
    if resource.operation_type == "activate":
        return resource
    if resource.device_auth_status == "legacy" or resource.lifecycle_status == "deleted":
        raise ConflictError("This resource is not eligible for device activation.")

    if resource.azure_sandbox_id is None:
        if resource.provisioning_status not in ("awaiting_activation", "awaiting_delivery", "failed"):
            raise ConflictError("The resource is not awaiting activation.")
        if resource.device_auth_status == "pat_ready":
            if (
                resource.provisioning_status != "failed"
                or resource.failed_operation_type != "activate"
                or not resource.pat_credential_name
            ):
                raise ConflictError("The PAT credential is not available for retry.")
            stage = "pat_credential_check"
        else:
            stage = "queued"
    else:
        if (
            resource.provisioning_status not in ("failed", "awaiting_reauthorization")
            or resource.lifecycle_status != "running"
            or resource.failed_operation_type != "activate"
        ):
            raise ConflictError("The existing Sandbox is not available for activation.")
        stage = (
            "pat_host_start" if resource.device_auth_status == "pat_ready"
            else "host_start" if resource.device_auth_status == "authorized" else "device_start"
        )

    conditions = [
        SandboxResource.id == resource_id,
        SandboxResource.owner_user_id == actor.id,
        SandboxResource.operation_type.is_(None),
        SandboxResource.provisioning_status == resource.provisioning_status,
        SandboxResource.lifecycle_status == resource.lifecycle_status,
        SandboxResource.device_auth_status == resource.device_auth_status,
    ]
    if resource.azure_sandbox_id is None:
        conditions.append(SandboxResource.azure_sandbox_id.is_(None))
        if stage == "pat_credential_check":
            conditions.extend([
                SandboxResource.failed_operation_type == "activate",
                SandboxResource.pat_credential_name == resource.pat_credential_name,
            ])
    else:
        conditions.append(SandboxResource.azure_sandbox_id == resource.azure_sandbox_id)
        conditions.append(SandboxResource.failed_operation_type == "activate")
    result = session.execute(
        update(SandboxResource)
        .where(*conditions)
        .values(
            provisioning_status="queued" if stage == "queued" else "initializing",
            operation_type="activate",
            operation_stage=stage,
            operation_id=new_uuid(),
            device_auth_status=(
                "pat_ready" if stage in ("pat_host_start", "pat_credential_check")
                else "authorized" if stage == "host_start" else "starting"
            ),
            device_user_code_ciphertext=None,
            device_code_expires_at=None,
            attempt_count=0,
            next_attempt_at=utcnow(),
            last_error_code=None,
            user_error_message=None,
            diagnostic_details=None,
            readiness_status="not_checked",
            manual_readiness_by=None,
            manual_readiness_at=None,
            updated_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        current = _resource(session, resource_id)
        if current.owner_user_id == actor.id and current.operation_type == "activate":
            return current
        raise ConflictError("The resource operation has changed.")
    audit(session, actor.id, "resource", resource.id, "activation_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def cancel_activation(session: Session, actor: User, resource_id: str) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id:
        raise ForbiddenError("Only the resource owner can cancel activation.")
    if (
        resource.operation_type != "activate"
        or resource.operation_stage not in ("queued", "device_start", "device_poll")
        or resource.device_auth_status in ("pat_pending", "pat_ready")
    ):
        raise ConflictError("Activation cannot be cancelled at this stage.")
    values = {
        "device_user_code_ciphertext": None,
        "device_code_expires_at": None,
        "updated_at": utcnow(),
    }
    if resource.operation_stage == "device_poll":
        values.update(operation_stage="cancel_device", device_auth_status="cancelling", next_attempt_at=utcnow())
    elif resource.azure_sandbox_id is None:
        values.update(
            provisioning_status="awaiting_activation",
            operation_type=None,
            operation_stage=None,
            operation_id=None,
            next_attempt_at=None,
            device_auth_status="not_started",
        )
    else:
        values.update(
            provisioning_status="failed",
            operation_type=None,
            operation_stage="failed",
            failed_operation_type="activate",
            next_attempt_at=None,
            device_auth_status="cancelled",
            last_error_code="device_authorization_cancelled",
            user_error_message="Device authorization was cancelled. The Sandbox is still running.",
        )
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.owner_user_id == actor.id,
            SandboxResource.operation_type == "activate",
            SandboxResource.operation_id == resource.operation_id,
            SandboxResource.operation_stage == resource.operation_stage,
            or_(SandboxResource.lease_expires_at.is_(None), SandboxResource.lease_expires_at < utcnow()),
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The activation is currently changing; try again shortly.")
    audit(session, actor.id, "resource", resource.id, "activation_cancel_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def enqueue_resource_operation(
    session: Session, actor: User, resource_id: str, operation: str
) -> SandboxResource:
    if operation not in ("stop", "resume"):
        raise ServiceError("Invalid resource operation.")
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id:
        raise ForbiddenError("Only the resource owner can stop or resume it.")
    expected_state = "running" if operation == "stop" else "stopped"
    next_state = "stopping" if operation == "stop" else "resuming"
    allowed_delivery_states = (
        ("completed", "failed", "awaiting_reauthorization")
        if operation == "stop"
        else ("completed", "failed")
    )
    conditions = [
        SandboxResource.id == resource_id,
        SandboxResource.owner_user_id == actor.id,
        SandboxResource.operation_type.is_(None),
        SandboxResource.azure_sandbox_id.is_not(None),
        SandboxResource.provisioning_status.in_(allowed_delivery_states),
        SandboxResource.lifecycle_status == expected_state,
    ]
    if operation == "resume":
        conditions.append(or_(
            resource_authorization_is_valid(),
            and_(
                SandboxResource.failed_operation_type == "activate",
                SandboxResource.device_auth_status.in_(("not_started", "failed", "expired", "cancelled")),
            ),
        ))
    result = session.execute(
        update(SandboxResource)
        .where(*conditions)
        .values(
            operation_type=operation,
            operation_stage="queued",
            operation_id=new_uuid(),
            attempt_count=0,
            next_attempt_at=utcnow(),
            lifecycle_status=next_state,
            readiness_status="not_checked",
            manual_readiness_by=None,
            manual_readiness_at=None,
            updated_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("Resource is not in a state that permits this operation.")
    if operation == "stop":
        from .keepalive import invalidate_plan
        invalidate_plan(session, resource_id)
    audit(session, actor.id, "resource", resource.id, operation, request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def refresh_resource_status(
    session: Session, actor: User, resource_id: str, *, is_admin: bool = False
) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id and not is_admin:
        raise ForbiddenError("Only the resource owner or an administrator can refresh its state.")
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.owner_user_id == resource.owner_user_id,
            SandboxResource.operation_type.is_(None),
            SandboxResource.azure_sandbox_id.is_not(None),
            SandboxResource.provisioning_status != "needs_reconciliation",
            SandboxResource.lifecycle_status != "deleted",
        )
        .values(
            operation_type="refresh",
            operation_stage="queued",
            operation_id=new_uuid(),
            attempt_count=0,
            next_attempt_at=utcnow(),
            readiness_status="not_checked",
            manual_readiness_by=None,
            manual_readiness_at=None,
            updated_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("Resource is not in a state that permits refreshing.")
    audit(session, actor.id, "resource", resource.id, "status_refresh_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def confirm_readiness(
    session: Session,
    actor: User,
    resource_id: str,
    reason: str = "",
    *,
    is_admin: bool = False,
) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.owner_user_id != actor.id and not is_admin:
        raise ForbiddenError("Only the resource owner or an administrator can confirm readiness.")
    reason = reason.strip()
    if len(reason) > 4000:
        raise ServiceError("Confirmation note is too long.")
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.operation_type.is_(None),
            SandboxResource.provisioning_status == "completed",
            SandboxResource.lifecycle_status == "running",
            SandboxResource.readiness_status == "manual_verification_required",
            resource_authorization_is_valid(),
        )
        .values(
            readiness_status="ready",
            manual_readiness_by=actor.id,
            manual_readiness_at=utcnow(),
            updated_at=utcnow(),
        )
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("Resource is not awaiting manual readiness confirmation.")
    audit(
        session, actor.id, "resource", resource.id, "manual_readiness_confirmed", reason, resource.request_id
    )
    session.commit()
    session.refresh(resource)
    return resource


def reconcile_created_resource(
    session: Session, actor: User, resource_id: str, candidate_id: str
) -> SandboxResource:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._~-]{0,254}", candidate_id) or candidate_id in (".", ".."):
        raise ServiceError("Invalid Azure Sandbox identifier.")
    resource = _resource(session, resource_id)
    if (
        resource.provisioning_status != "needs_reconciliation"
        or resource.failed_operation_type != "create"
        or resource.azure_sandbox_id is not None
        or resource.operation_type is not None
        or not resource.operation_id
    ):
        raise ConflictError("Only an uncertain create without an Azure identifier can be reconciled this way.")
    source_operation_id = resource.operation_id
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.provisioning_status == "needs_reconciliation",
            SandboxResource.failed_operation_type == "create",
            SandboxResource.azure_sandbox_id.is_(None),
            SandboxResource.operation_type.is_(None),
            SandboxResource.operation_id == source_operation_id,
        )
        .values(
            operation_type="reconcile_create",
            operation_stage="queued",
            operation_id=new_uuid(),
            reconciliation_candidate_id=candidate_id,
            reconciliation_source_operation_id=source_operation_id,
            attempt_count=0,
            next_attempt_at=utcnow(),
            lease_owner=None,
            lease_expires_at=None,
            user_error_message="An administrator is checking a possible existing Sandbox.",
            updated_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The resource operation has changed.")
    audit(session, actor.id, "resource", resource.id, "create_reconciliation_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def retry_resource(session: Session, actor: User, resource_id: str) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.provisioning_status == "needs_reconciliation":
        raise ConflictError("The operation outcome is uncertain; reconcile it before retrying.")
    if resource.operation_type is not None or not resource.failed_operation_type:
        raise ConflictError("There is no failed operation available to retry.")
    operation = resource.failed_operation_type
    if operation not in ("create", "initialize", "stop", "resume", "delete"):
        raise ConflictError("The failed operation cannot be retried.")
    if (operation == "create") != (resource.azure_sandbox_id is None):
        raise ConflictError("The Azure resource identifier is inconsistent with the failed operation.")
    if operation in ("create", "initialize") and resource.provisioning_status != "failed":
        raise ConflictError("Delivery is not in a state that permits retrying.")
    if operation == "initialize" and resource.lifecycle_status != "running":
        raise ConflictError("Start the Sandbox before retrying initialization.")
    values = {
        "operation_type": operation,
        "operation_stage": "queued",
        "operation_id": new_uuid(),
        "attempt_count": 0,
        "next_attempt_at": utcnow(),
        "last_error_code": None,
        "user_error_message": None,
        "diagnostic_details": None,
        "readiness_status": "not_checked",
        "updated_at": utcnow(),
    }
    if operation == "create":
        values["provisioning_status"] = "queued"
    elif operation == "initialize":
        values["provisioning_status"] = "initializing"
    else:
        values["lifecycle_status"] = {"stop": "stopping", "resume": "resuming", "delete": "deleting"}[operation]
    conditions = [
        SandboxResource.id == resource_id,
        SandboxResource.operation_type.is_(None),
        SandboxResource.provisioning_status != "needs_reconciliation",
        SandboxResource.failed_operation_type == operation,
    ]
    if operation in ("create", "initialize"):
        conditions.extend([SandboxResource.provisioning_status == "failed", owner_authorization_is_valid()])
    if operation == "initialize":
        conditions.append(SandboxResource.lifecycle_status == "running")
    result = session.execute(
        update(SandboxResource).where(*conditions).values(**values).execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The resource operation has changed.")
    audit(session, actor.id, "resource", resource.id, "retry", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource


def delete_resource(session: Session, actor: User, resource_id: str) -> SandboxResource:
    resource = _resource(session, resource_id)
    if resource.provisioning_status == "needs_reconciliation":
        raise ConflictError("The create outcome is uncertain; reconcile it before deletion.")
    if resource.operation_type is not None or resource.lifecycle_status == "deleted":
        raise ConflictError("The resource cannot be deleted while another operation is active.")
    values = {
        "readiness_status": "not_ready",
        "manual_readiness_by": None,
        "manual_readiness_at": None,
        "updated_at": utcnow(),
    }
    if resource.azure_sandbox_id is None:
        values["lifecycle_status"] = "deleted"
    else:
        values.update(
            operation_type="delete",
            operation_stage="queued",
            operation_id=new_uuid(),
            next_attempt_at=utcnow(),
            attempt_count=0,
            lifecycle_status="deleting",
        )
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.operation_type.is_(None),
            SandboxResource.provisioning_status != "needs_reconciliation",
            SandboxResource.lifecycle_status != "deleted",
        )
        .values(**values)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("The resource operation has changed.")
    from .keepalive import invalidate_plan
    invalidate_plan(session, resource_id, disable=True)
    audit(session, actor.id, "resource", resource.id, "delete_requested", request_id=resource.request_id)
    session.commit()
    session.refresh(resource)
    return resource
