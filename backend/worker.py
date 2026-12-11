"""Persisted, lease-based Sandbox operations."""

import argparse
import logging
import os
import re
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Protocol
from uuid import UUID, uuid4

from sqlalchemy import and_, case, create_engine, func, or_, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from .azure_sandboxes import (
    AmbiguousCreateError,
    AmbiguousOperationError,
    AzureSandboxAccessDenied,
    AzureSandboxAuthenticationError,
    AzureSandboxCommandError,
    AzureSandboxError,
    AzureSandboxHttpError,
    create_client_from_env,
)
from .database import database_connect_args, require_current_schema
from .configuration import ConfigurationError, normalize_settings, validate_azure
from .device_codes import DeviceCodeCipher, DeviceCodeError
from .device_flow import DeviceFlowDriver, DeviceFlowError, DeviceFlowStatus, MAX_DEVICE_FLOW_SECONDS
from .models import SandboxResource, User, utcnow
from .sandbox_host import check_copilot_model_list, start_pat_host
from .service import audit, has_valid_authorization, is_valid_environment_name, resource_authorization_is_valid
from .wechat_codes import WechatCodeError, WechatQrCipher
from .wechat_worker import WechatWorker


LOG = logging.getLogger(__name__)
HEARTBEAT_PATH = Path(os.getenv("WORKER_HEARTBEAT_PATH", "/tmp/copilot-sandbox-worker.heartbeat"))
STATE_POLL_INTERVAL_SECONDS = 5
MAX_STATE_POLLS = 60


class SandboxClient(Protocol):
    def create(
        self, *, disk_name: str, labels: dict[str, str], disk_image_is_public: bool = True,
        cpu: str | None = None, memory: str | None = None, auto_suspend_seconds: int = 1800,
        credential_name: str | None = None,
        diagnose_error: bool = False,
    ) -> dict: ...
    def get(self, sandbox_id: str) -> dict: ...
    def stop(self, sandbox_id: str) -> dict: ...
    def resume(self, sandbox_id: str) -> dict: ...
    def delete(self, sandbox_id: str) -> None: ...
    def get_credential_state(self, name: str) -> str: ...
    def execute_command(self, sandbox_id: str, *, command: str, args: list[str], working_directory: str | None = None) -> dict: ...


class HostInitializationError(RuntimeError):
    pass


HostInitializer = Callable[[SandboxClient, SandboxResource, User], None]


@dataclass(frozen=True)
class Claim:
    resource_id: str
    operation_id: str
    worker_id: str


def claim_next(session: Session, *, worker_id: str, lease_seconds: int) -> Claim | None:
    now = utcnow()
    available = or_(SandboxResource.lease_expires_at.is_(None), SandboxResource.lease_expires_at < now)
    due = or_(SandboxResource.next_attempt_at.is_(None), SandboxResource.next_attempt_at <= now)
    processable = or_(
        SandboxResource.provisioning_status != "needs_reconciliation",
        SandboxResource.operation_type == "reconcile_create",
    )
    candidate = session.execute(
        select(SandboxResource.id, SandboxResource.operation_id, SandboxResource.operation_type)
        .where(
            SandboxResource.operation_type.is_not(None),
            ~SandboxResource.operation_type.like("wechat_%"),
            SandboxResource.operation_id.is_not(None),
            processable,
            available,
            due,
        )
        .order_by(SandboxResource.created_at, SandboxResource.id)
        .limit(1)
    ).first()
    if candidate is None:
        session.rollback()
        return None
    resource_id, operation_id, operation_type = candidate
    result = session.execute(
        update(SandboxResource)
        .where(
            SandboxResource.id == resource_id,
            SandboxResource.operation_id == operation_id,
            SandboxResource.operation_type == operation_type,
            processable,
            available,
            due,
        )
        .values(
            lease_owner=worker_id,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            attempt_count=SandboxResource.attempt_count + 1,
            updated_at=now,
        )
    )
    session.commit()
    if result.rowcount != 1 or operation_id is None:
        return None
    return Claim(resource_id, operation_id, worker_id)


class SandboxWorker:
    def __init__(
        self,
        engine: Engine,
        client: SandboxClient,
        *,
        disk_name: str,
        worker_id: str,
        initializer: HostInitializer | None = None,
        pat_initializer: HostInitializer | None = None,
        device_flow: DeviceFlowDriver | None = None,
        device_code_cipher: DeviceCodeCipher | None = None,
        lease_seconds: int = 120,
        disk_image_is_public: bool = True,
        cpu: str | None = None,
        memory: str | None = None,
        auto_suspend_seconds: int = 1800,
        diagnostic_resource_id: str | None = None,
        wechat_cipher: WechatQrCipher | None = None,
        wechat_available: bool = False,
        keepalive_enabled: bool = False,
    ):
        if (
            not disk_name or not worker_id or lease_seconds < 90
            or bool(cpu) != bool(memory) or auto_suspend_seconds < 1
        ):
            raise ValueError("A disk image, worker ID, valid lease, paired resources and positive idle timeout are required.")
        self.engine = engine
        self.client = client
        self.disk_name = disk_name
        self.worker_id = worker_id
        self.initializer = initializer
        self.pat_initializer = pat_initializer
        self.device_flow = device_flow
        self.device_code_cipher = device_code_cipher
        self.lease_seconds = lease_seconds
        self.disk_image_is_public = disk_image_is_public
        self.cpu = cpu or None
        self.memory = memory or None
        self.auto_suspend_seconds = auto_suspend_seconds
        self.keepalive_enabled = keepalive_enabled
        self.diagnostic_resource_id = str(UUID(diagnostic_resource_id)) if diagnostic_resource_id else None
        self.wechat_worker = WechatWorker(
            engine, client, worker_id=worker_id, cipher=wechat_cipher,
            available=wechat_available, lease_seconds=lease_seconds,
        )

    def run_once(self) -> bool:
        with Session(self.engine) as session:
            claim = claim_next(session, worker_id=self.worker_id, lease_seconds=self.lease_seconds)
        if claim is None:
            return self.wechat_worker.run_once()
        self._process(claim)
        return True

    def _write(self, claim: Claim, values: dict, *, action: str | None = None) -> bool:
        with Session(self.engine) as session:
            resource = session.get(SandboxResource, claim.resource_id)
            if resource is None:
                return False
            result = session.execute(
                update(SandboxResource)
                .where(
                    SandboxResource.id == claim.resource_id,
                    SandboxResource.operation_id == claim.operation_id,
                    SandboxResource.lease_owner == claim.worker_id,
                    SandboxResource.lease_expires_at > utcnow(),
                )
                .values(**values, updated_at=utcnow())
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                session.rollback()
                LOG.warning("Resource operation lease was lost; result was not applied")
                return False
            if action == "host_initialization_finished" and self.keepalive_enabled and resource.copilot_initialized_at is None:
                from .keepalive import register_plan
                session.expire(resource)
                session.refresh(resource)
                if resource.provisioning_status == "completed":
                    register_plan(session, resource, now=utcnow())
            if action == "resume_completed":
                from .keepalive import reset_plan_after_resume
                reset_plan_after_resume(session, resource.id)
            if action:
                audit(session, None, "resource", resource.id, action, request_id=resource.request_id)
            session.commit()
            return True

    def _release(self, claim: Claim, values: dict, *, action: str | None = None) -> bool:
        return self._write(
            claim,
            {**values, "lease_owner": None, "lease_expires_at": None},
            action=action,
        )

    def _needs_reconciliation(self, claim: Claim, operation: str) -> None:
        if operation == "update_pat":
            with Session(self.engine) as session:
                resource = session.get(SandboxResource, claim.resource_id)
                applied = resource is not None and resource.pat_update_status == "applied"
                stage = resource.operation_stage if resource else None
            values = {
                "operation_type": None, "operation_stage": "reconciliation_required",
                "failed_operation_type": "update_pat", "next_attempt_at": None,
                "pat_update_status": "applied" if applied else "unknown",
                "pat_verification_status": "unknown", "readiness_status": "not_ready",
                "last_error_code": "operation_outcome_unknown",
                "user_error_message": "The PAT update or verification outcome is unknown; review it before retrying.",
            }
            if not applied or stage == "pat_update_resume_in_flight":
                values["provisioning_status"] = "needs_reconciliation"
            if stage == "pat_update_resume_in_flight":
                values["lifecycle_status"] = "unknown"
            self._release(claim, values, action="pat_update_needs_reconciliation")
            return
        self._release(
            claim,
            {
                "provisioning_status": "needs_reconciliation",
                "lifecycle_status": "unknown",
                "readiness_status": "not_ready",
                "operation_type": None,
                "operation_stage": "reconciliation_required",
                "failed_operation_type": operation,
                "next_attempt_at": None,
                "last_error_code": "operation_outcome_unknown",
                "user_error_message": "The operation outcome is unknown; an administrator must reconcile it.",
                "diagnostic_details": "The remote operation may have completed. Do not repeat it before reconciliation.",
                "device_auth_status": case(
                    (SandboxResource.device_auth_status.in_(("legacy", "pat_ready")), SandboxResource.device_auth_status),
                    else_="unknown",
                ),
                "device_user_code_ciphertext": None,
                "device_code_expires_at": None,
            },
            action="operation_needs_reconciliation",
        )

    def _failed(
        self, claim: Claim, operation: str, code: str, message: str, *, lifecycle_status: str | None = None
    ) -> None:
        values = {
            "operation_type": None,
            "operation_stage": "failed",
            "failed_operation_type": operation,
            "next_attempt_at": None,
            "last_error_code": code,
            "user_error_message": message,
            "diagnostic_details": message,
            "readiness_status": "not_ready",
        }
        if operation in ("create", "initialize", "activate"):
            values["provisioning_status"] = "failed"
        elif operation != "update_pat":
            values["lifecycle_status"] = "unknown"
        if operation == "update_pat":
            values.update(pat_verification_status="failed")
        if operation == "activate":
            values.update(
                device_auth_status=case(
                    (SandboxResource.device_auth_status.in_(("authorized", "pat_ready")), SandboxResource.device_auth_status),
                    else_="failed",
                ),
                device_user_code_ciphertext=None,
                device_code_expires_at=None,
            )
        if lifecycle_status is not None:
            values["lifecycle_status"] = lifecycle_status
        self._release(claim, values, action="operation_failed")

    def _await_authorization(self, claim: Claim) -> None:
        self._release(
            claim,
            {
                "provisioning_status": "awaiting_reauthorization",
                "readiness_status": "not_ready",
                "operation_type": None,
                "operation_stage": None,
                "next_attempt_at": None,
                "last_error_code": "copilot_authorization_required",
                "user_error_message": "Copilot reauthorization is required.",
            },
            action="copilot_reauthorization_required",
        )

    def _process(self, claim: Claim) -> None:
        with Session(self.engine, expire_on_commit=False) as session:
            resource = session.get(SandboxResource, claim.resource_id)
            if (
                resource is None
                or resource.operation_id != claim.operation_id
                or resource.lease_owner != claim.worker_id
            ):
                return
            operation = resource.operation_type
            stage = resource.operation_stage
            owner = session.get(User, resource.owner_user_id)
            sandbox_type = None
            if operation in ("create", "activate") and stage == "queued":
                application = resource.application
                sandbox_type = application.sandbox_type if application else None

        if operation is None or owner is None:
            self._failed(claim, operation or "unknown", "operation_invalid", "The operation is invalid.")
            return
        if operation == "reconcile_create" and stage == "queued":
            self._reconcile_created_resource(claim, resource)
            return
        if operation == "refresh" and stage == "queued":
            self._refresh_state(claim, resource)
            return
        if stage and stage.endswith("_in_flight"):
            self._needs_reconciliation(
                claim, "create" if operation == "activate" and stage == "create_in_flight" else operation
            )
            return
        if operation == "update_pat":
            self._update_pat(claim, resource)
            return
        if operation == "activate":
            if resource.device_auth_status in ("pat_pending", "pat_ready"):
                if self.pat_initializer is None:
                    self._failed(claim, operation, "host_initializer_unavailable", "PAT host initialization is unavailable.")
                elif stage == "pat_credential_check":
                    self._check_pat_credential(claim, resource)
                elif stage == "queued" and resource.device_auth_status == "pat_ready":
                    self._create(claim, resource, sandbox_type, activation=True)
                elif stage == "awaiting_running":
                    self._check_created(claim, resource)
                elif stage == "pat_host_start" and resource.device_auth_status == "pat_ready":
                    self._initialize(claim, resource, owner, operation="activate")
                else:
                    self._failed(claim, operation, "operation_invalid", "The PAT operation stage is invalid.")
                return
            if self.device_flow is None or self.initializer is None or self.device_code_cipher is None:
                self._failed(
                    claim, operation, "activation_unavailable",
                    "Device authorization or host initialization is unavailable; no new Sandbox was created.",
                )
                return
            if stage == "queued":
                self._create(claim, resource, sandbox_type, activation=True)
            elif stage == "awaiting_running":
                self._check_created(claim, resource)
            elif stage == "device_start":
                self._start_device_flow(claim, resource)
            elif stage == "device_poll":
                self._poll_device_flow(claim, resource, owner)
            elif stage == "cancel_device":
                self._cancel_device_flow(claim, resource)
            elif stage == "expire_device":
                self._cancel_device_flow(claim, resource, expired=True)
            elif stage == "host_start":
                self._initialize(claim, resource, owner, operation="activate")
            else:
                self._failed(claim, operation, "operation_invalid", "The operation stage is invalid.")
            return
        if operation in ("create", "initialize"):
            if not has_valid_authorization(owner) or not owner.copilot_token_ciphertext:
                self._await_authorization(claim)
                return
            if self.initializer is None:
                self._failed(
                    claim,
                    operation,
                    "host_initializer_unavailable",
                    (
                        "Copilot host initialization is not yet available; no new Sandbox was created."
                        if operation == "create"
                        else "Copilot host initialization is not yet available; the Sandbox was retained."
                    ),
                )
                return

        if operation == "stop" and stage == "awaiting_stopped":
            self._check_lifecycle_state(claim, resource, "stop")
            return
        if operation == "resume" and stage == "awaiting_running":
            self._check_lifecycle_state(claim, resource, "resume")
            return
        if operation == "initialize" and stage == "awaiting_running":
            self._check_created(claim, resource)
            return
        if stage != "queued":
            self._failed(claim, operation, "operation_invalid", "The operation stage is invalid.")
            return
        if operation == "initialize":
            self._initialize(claim, resource, owner)
            return
        if operation == "create":
            self._create(claim, resource, sandbox_type)
            return
        if operation in ("stop", "resume", "delete"):
            self._lifecycle(claim, resource, operation)
            return
        self._failed(claim, operation, "operation_invalid", "The operation type is invalid.")

    def _refresh_state(self, claim: Claim, resource: SandboxResource) -> None:
        sandbox_id = resource.azure_sandbox_id
        try:
            if not sandbox_id:
                raise AzureSandboxError("The Sandbox identifier is missing.")
            result = self.client.get(sandbox_id)
        except (AzureSandboxError, ValueError):
            LOG.warning("Could not refresh Azure Sandbox state")
            result = {}
        state = result.get("state")
        if result.get("id") != sandbox_id or state not in ("Running", "Stopped", "Disabled"):
            self._release(
                claim,
                {
                    "lifecycle_status": "unknown",
                    "readiness_status": "not_ready",
                    "operation_type": None,
                    "operation_stage": "refresh_failed",
                    "next_attempt_at": None,
                },
                action="status_refresh_failed",
            )
            return
        if state == "Running":
            readiness = case(
                (and_(resource_authorization_is_valid(), SandboxResource.provisioning_status == "completed"),
                 "manual_verification_required"),
                else_="not_ready",
            )
        else:
            readiness = "not_checked" if state == "Stopped" else "not_ready"
        self._release(
            claim,
            {
                "lifecycle_status": {"Running": "running", "Stopped": "stopped", "Disabled": "disabled"}[state],
                "readiness_status": readiness,
                "operation_type": None,
                "operation_stage": None,
                "next_attempt_at": None,
            },
            action="status_refresh_completed",
        )

    def _reconciliation_failed(self, claim: Claim, source_operation_id: str | None, message: str) -> None:
        self._release(
            claim,
            {
                "provisioning_status": "needs_reconciliation",
                "lifecycle_status": "unknown",
                "readiness_status": "not_ready",
                "operation_type": None,
                "operation_stage": "reconciliation_required",
                "operation_id": source_operation_id,
                "reconciliation_candidate_id": None,
                "reconciliation_source_operation_id": None,
                "failed_operation_type": "create",
                "next_attempt_at": None,
                "last_error_code": "reconciliation_unverified",
                "user_error_message": message,
                "diagnostic_details": "The original create remains uncertain. Do not retry creation.",
            },
            action="create_reconciliation_unverified",
        )

    def _reconcile_created_resource(self, claim: Claim, resource: SandboxResource) -> None:
        candidate_id = resource.reconciliation_candidate_id
        source_operation_id = resource.reconciliation_source_operation_id
        if not candidate_id or not source_operation_id:
            self._reconciliation_failed(claim, source_operation_id, "The reconciliation request is incomplete.")
            return
        try:
            result = self.client.get(candidate_id)
        except (AzureSandboxError, ValueError):
            self._reconciliation_failed(
                claim, source_operation_id, "The candidate Sandbox could not be verified; creation remains uncertain."
            )
            return
        labels = result.get("labels")
        state = result.get("state")
        if (
            result.get("id") != candidate_id
            or not isinstance(labels, dict)
            or labels.get("platform-resource") != resource.id
            or labels.get("platform-operation") != source_operation_id
            or state not in ("Running", "Stopped")
        ):
            self._reconciliation_failed(
                claim, source_operation_id, "The candidate identity or state could not be verified."
            )
            return
        try:
            self._release(
                claim,
                {
                    "azure_sandbox_id": candidate_id,
                    "provisioning_status": "failed",
                    "lifecycle_status": "running" if state == "Running" else "stopped",
                    "readiness_status": "not_ready",
                    "operation_type": None,
                    "operation_stage": "failed",
                    "operation_id": source_operation_id,
                    "reconciliation_candidate_id": None,
                    "reconciliation_source_operation_id": None,
                    "failed_operation_type": case(
                        (SandboxResource.device_auth_status == "legacy", "initialize"), else_="activate"
                    ),
                    "device_auth_status": case(
                        (SandboxResource.device_auth_status.in_(("legacy", "pat_ready")), SandboxResource.device_auth_status),
                        else_="not_started",
                    ),
                    "next_attempt_at": None,
                    "last_error_code": case(
                        (SandboxResource.device_auth_status == "pat_ready", "host_initialization_required"),
                        (SandboxResource.device_auth_status != "legacy", "device_authorization_required"),
                        (resource_authorization_is_valid(), "host_initialization_required"),
                        else_="copilot_authorization_required",
                    ),
                    "user_error_message": case(
                        (
                            SandboxResource.device_auth_status == "pat_ready",
                            "An existing Sandbox was verified; host initialization is still required.",
                        ),
                        (
                            SandboxResource.device_auth_status != "legacy",
                            "An existing Sandbox was verified; the owner must start device authorization.",
                        ),
                        (
                            resource_authorization_is_valid(),
                            "An existing Sandbox was verified; host initialization is still required.",
                        ),
                        else_="The existing Sandbox was verified; Copilot reauthorization is required.",
                    ),
                    "diagnostic_details": "The candidate ID and original creation labels matched Azure.",
                },
                action="create_reconciliation_matched",
            )
        except IntegrityError:
            LOG.warning("A database constraint prevented attaching the candidate Sandbox")
            self._reconciliation_failed(
                claim, source_operation_id, "A database conflict prevented associating the candidate Sandbox."
            )

    def _check_pat_credential(self, claim: Claim, resource: SandboxResource) -> None:
        if not resource.pat_credential_name:
            self._failed(claim, "activate", "pat_credential_missing", "The PAT credential reference is missing.")
            return
        try:
            state = self.client.get_credential_state(resource.pat_credential_name)
        except AzureSandboxError:
            self._failed(claim, "activate", "pat_credential_read_failed", "The PAT credential state could not be read.")
            return
        if state == "Ready":
            self._release(claim, {
                "device_auth_status": "pat_ready", "operation_stage": "queued",
                "next_attempt_at": utcnow(), "attempt_count": 0,
            })
        elif state in ("Creating", "Pending", "Provisioning") and resource.attempt_count < MAX_STATE_POLLS:
            self._release(claim, {"next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS)})
        else:
            self._failed(claim, "activate", "pat_credential_not_ready", "The PAT credential is not ready.")

    def _update_pat(self, claim: Claim, resource: SandboxResource) -> None:
        stage = resource.operation_stage
        if not resource.azure_sandbox_id or not resource.pat_credential_name or not resource.pat_activated_at:
            self._needs_reconciliation(claim, "update_pat")
            return
        if stage == "pat_update_credential_check":
            try:
                state = self.client.get_credential_state(resource.pat_credential_name)
            except AzureSandboxError:
                state = None
            if state == "Ready":
                self._release(claim, {
                    "pat_update_status": "applied", "pat_updated_at": utcnow(),
                    "pat_verification_status": "pending", "operation_stage": "pat_update_prepare",
                    "next_attempt_at": utcnow(), "attempt_count": 0,
                }, action="pat_update_applied")
            elif (state is None or state in ("Creating", "Pending", "Provisioning")) and resource.attempt_count < MAX_STATE_POLLS:
                self._release(claim, {"next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS)})
            else:
                self._needs_reconciliation(claim, "update_pat")
            return
        if stage in ("pat_update_prepare", "pat_update_awaiting_running"):
            try:
                remote = self.client.get(resource.azure_sandbox_id)
                if remote.get("id") != resource.azure_sandbox_id:
                    self._needs_reconciliation(claim, "update_pat")
                    return
                state = remote.get("state")
                if state == "Running":
                    self._release(claim, {
                        "operation_stage": "pat_update_verify", "lifecycle_status": "running",
                        "next_attempt_at": utcnow(), "attempt_count": 0,
                    })
                elif state == "Stopped" and stage == "pat_update_prepare":
                    if not self._write(claim, {"operation_stage": "pat_update_resume_in_flight"}):
                        return
                    self.client.resume(resource.azure_sandbox_id)
                    self._release(claim, {
                        "operation_stage": "pat_update_awaiting_running", "lifecycle_status": "resuming",
                        "next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS), "attempt_count": 0,
                    })
                elif state in ("Starting", "Resuming", "Stopping", "Stopped") and resource.attempt_count < MAX_STATE_POLLS:
                    self._release(claim, {
                        "next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS),
                    })
                else:
                    self._failed(claim, "update_pat", "pat_model_check_not_running", "The credential was updated, but the Sandbox is not running.")
            except AmbiguousOperationError:
                self._needs_reconciliation(claim, "update_pat")
            except AzureSandboxError:
                self._failed(claim, "update_pat", "pat_model_check_unavailable", "The credential was updated, but the Sandbox could not be prepared for checking.")
            return
        if stage == "pat_update_verify":
            if not self._write(claim, {"operation_stage": "pat_update_verify_in_flight"}):
                return
            try:
                check_copilot_model_list(self.client, resource.azure_sandbox_id)
            except AmbiguousOperationError:
                self._needs_reconciliation(claim, "update_pat")
                return
            except AzureSandboxCommandError as error:
                code = {
                    30: "pat_model_check_unsupported", 31: "pat_model_check_auth_failed",
                    32: "pat_model_check_request_failed", 33: "pat_model_check_empty",
                    34: "pat_model_check_timeout", 35: "pat_model_check_unsupported",
                }.get(error.exit_code, "pat_model_check_failed")
                self._failed(claim, "update_pat", code, "The credential was updated, but the Copilot model-list check did not pass.")
                return
            except (AzureSandboxError, ValueError, OSError):
                self._failed(claim, "update_pat", "pat_model_check_failed", "The credential was updated, but the Copilot model-list check did not pass.")
                return
            self._release(claim, {
                "operation_type": None, "operation_stage": None, "next_attempt_at": None,
                "pat_verification_status": "passed", "pat_verified_at": utcnow(),
                "device_auth_status": "pat_ready", "failed_operation_type": None,
                "provisioning_status": "completed",
                "readiness_status": "manual_verification_required",
                "last_error_code": None, "user_error_message": None,
            }, action="pat_model_list_checked")
            return
        self._needs_reconciliation(claim, "update_pat")

    def _create(
        self, claim: Claim, resource: SandboxResource, sandbox_type: str | None, *, activation: bool = False,
    ) -> None:
        if sandbox_type != "copilot" or not is_valid_environment_name(resource.environment_name):
            self._failed(
                claim, "activate" if activation else "create", "azure_create_invalid_configuration",
                "Sandbox creation requires a Copilot resource with a valid environment name.",
            )
            return
        if not self._write(
            claim, {"operation_stage": "create_in_flight", "provisioning_status": "creating"}
        ):
            return
        try:
            options = {}
            if resource.device_auth_status == "pat_ready":
                if not resource.pat_credential_name:
                    raise ValueError("PAT credential reference is missing.")
                options["credential_name"] = resource.pat_credential_name
            if claim.resource_id == self.diagnostic_resource_id:
                options["diagnose_error"] = True
                self.diagnostic_resource_id = None
            result = self.client.create(
                disk_name=self.disk_name,
                labels={
                    "platform-resource": resource.id,
                    "platform-operation": claim.operation_id,
                    "environment-name": resource.environment_name,
                    "type": "copilot cli",
                },
                disk_image_is_public=self.disk_image_is_public,
                cpu=self.cpu,
                memory=self.memory,
                auto_suspend_seconds=self.auto_suspend_seconds,
                **options,
            )
        except AmbiguousCreateError:
            self._needs_reconciliation(claim, "create")
            return
        except AzureSandboxAccessDenied:
            self._failed(
                claim, "activate" if activation else "create", "azure_access_denied",
                "Azure access was denied. An administrator should check Sandbox Group permissions and policies.",
            )
            return
        except AzureSandboxHttpError as error:
            category = f"_{error.diagnostic_category}" if error.diagnostic_category else ""
            self._failed(
                claim, "activate" if activation else "create", f"azure_create_http_{error.status_code}{category}",
                f"Azure Sandbox creation failed (HTTP {error.status_code}).",
            )
            return
        except AzureSandboxAuthenticationError:
            self._failed(claim, "activate" if activation else "create", "azure_identity_failed", "Azure service identity authentication failed.")
            return
        except ValueError:
            self._failed(claim, "activate" if activation else "create", "azure_create_invalid_configuration", "Sandbox creation configuration is invalid.")
            return
        except AzureSandboxError:
            self._failed(claim, "activate" if activation else "create", "azure_create_failed", "Azure Sandbox creation failed.")
            return
        sandbox_id = result.get("id")
        if not isinstance(sandbox_id, str) or not sandbox_id:
            self._needs_reconciliation(claim, "create")
            return
        state = result.get("state")
        if not isinstance(state, str):
            state = ""
        lifecycle_status = {"Running": "running", "Creating": "starting", "Stopped": "stopped"}.get(state, "unknown")
        self._release(
            claim,
            {
                "azure_sandbox_id": sandbox_id,
                "provisioning_status": "initializing",
                "lifecycle_status": lifecycle_status,
                "operation_type": "activate" if activation else "initialize",
                "operation_stage": "awaiting_running" if state == "Creating" else (
                    ("pat_host_start" if resource.device_auth_status == "pat_ready" else "device_start")
                    if activation else "queued"
                ),
                "next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS if state == "Creating" else 0),
                "attempt_count": 0,
                "failed_operation_type": None,
            },
            action="sandbox_created",
        )

    def _check_created(self, claim: Claim, resource: SandboxResource) -> None:
        operation = "activate" if resource.operation_type == "activate" else "initialize"
        if not resource.azure_sandbox_id or resource.lifecycle_status != "starting":
            self._failed(claim, operation, "sandbox_not_running", "The Sandbox is not known to be starting.")
            return
        try:
            status = self.client.get(resource.azure_sandbox_id)
        except AzureSandboxError:
            self._failed(claim, operation, "azure_read_failed", "The Sandbox state could not be read.")
            return
        state = status.get("state")
        if state == "Running":
            self._release(claim, {
                "lifecycle_status": "running",
                "operation_stage": (
                    "pat_host_start" if resource.device_auth_status == "pat_ready"
                    else "device_start" if operation == "activate" else "queued"
                ),
                "next_attempt_at": utcnow(), "attempt_count": 0,
            })
        elif state == "Creating" and resource.attempt_count < MAX_STATE_POLLS:
            self._release(claim, {"next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS)})
        else:
            self._failed(
                claim, operation, "sandbox_not_running", "The Sandbox did not reach running state.",
                lifecycle_status="stopped" if state == "Stopped" else "unknown",
            )

    def _start_device_flow(self, claim: Claim, resource: SandboxResource) -> None:
        sandbox_id = resource.azure_sandbox_id
        if not sandbox_id or resource.lifecycle_status != "running":
            self._failed(claim, "activate", "sandbox_not_running", "The Sandbox is not known to be running.")
            return
        try:
            current = self.client.get(sandbox_id)
        except AzureSandboxError:
            self._failed(claim, "activate", "azure_read_failed", "The Sandbox state could not be read.")
            return
        if current.get("id") != sandbox_id or current.get("state") != "Running":
            self._failed(claim, "activate", "sandbox_not_running", "The Sandbox is not running.")
            return
        if not self._write(claim, {"operation_stage": "device_start_in_flight"}):
            return
        try:
            if self.device_flow is None:
                raise DeviceFlowError("activation_unavailable")
            self.device_flow.start(self.client, sandbox_id, claim.operation_id)
        except AmbiguousOperationError:
            self._needs_reconciliation(claim, "activate")
            return
        except (AzureSandboxError, DeviceFlowError) as error:
            allowed = {
                "credential_store_unavailable", "copilot_cli_unavailable",
                "sandbox_home_invalid", "sandbox_home_insecure", "sandbox_home_not_fresh",
                "sandbox_home_unavailable", "activation_unavailable",
            }
            code = error.code if isinstance(error, DeviceFlowError) and error.code in allowed else "device_start_failed"
            self._failed(claim, "activate", code, "Device authorization could not be started. The Sandbox was retained.")
            return
        self._release(
            claim,
            {
                "device_auth_status": "starting",
                "device_code_expires_at": utcnow() + timedelta(seconds=MAX_DEVICE_FLOW_SECONDS),
                "operation_stage": "device_poll",
                "next_attempt_at": utcnow(),
                "attempt_count": 0,
            },
            action="device_authorization_started",
        )

    def _poll_device_flow(self, claim: Claim, resource: SandboxResource, owner: User) -> None:
        sandbox_id = resource.azure_sandbox_id
        if not sandbox_id or self.device_flow is None:
            self._needs_reconciliation(claim, "activate")
            return
        deadline = resource.device_code_expires_at
        if deadline is not None and deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if deadline is None:
            self._needs_reconciliation(claim, "activate")
            return
        if deadline <= utcnow():
            self._release(claim, {
                "device_user_code_ciphertext": None, "operation_stage": "expire_device", "next_attempt_at": utcnow(),
            })
            return
        try:
            status = self.device_flow.status(self.client, sandbox_id, claim.operation_id)
        except (AzureSandboxError, DeviceFlowError):
            if resource.attempt_count < 3:
                self._release(claim, {"next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS)})
            else:
                self._needs_reconciliation(claim, "activate")
            return
        if not isinstance(status, DeviceFlowStatus):
            self._needs_reconciliation(claim, "activate")
            return

        now = utcnow()
        if status.state == "starting":
            if resource.device_auth_status != "starting" or status.user_code is not None:
                self._needs_reconciliation(claim, "activate")
                return
            self._release(claim, {
                "next_attempt_at": now + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS), "attempt_count": 0,
            })
            return
        if status.state == "awaiting_user":
            expires_at = status.expires_at
            if isinstance(expires_at, datetime) and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            previous_expiry = resource.device_code_expires_at
            if previous_expiry is not None and previous_expiry.tzinfo is None:
                previous_expiry = previous_expiry.replace(tzinfo=timezone.utc)
            previous_code = None
            if resource.device_user_code_ciphertext is not None:
                try:
                    if self.device_code_cipher is None:
                        raise DeviceCodeError("Device-code encryption is unavailable.")
                    previous_code = self.device_code_cipher.decrypt(
                        resource.device_user_code_ciphertext, resource.id, claim.operation_id,
                    )
                except DeviceCodeError:
                    self._needs_reconciliation(claim, "activate")
                    return
            if (
                not isinstance(status.user_code, str)
                or not re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", status.user_code)
                or not isinstance(expires_at, datetime)
                or not now < expires_at <= now + timedelta(seconds=MAX_DEVICE_FLOW_SECONDS)
                or (previous_code is not None and previous_code != status.user_code)
                or (previous_expiry is not None and expires_at > previous_expiry)
            ):
                self._needs_reconciliation(claim, "activate")
                return
            if self.device_code_cipher is None:
                self._needs_reconciliation(claim, "activate")
                return
            self._release(
                claim,
                {
                    "device_auth_status": "awaiting_user",
                    "device_user_code_ciphertext": self.device_code_cipher.encrypt(
                        status.user_code, resource.id, claim.operation_id,
                    ),
                    "device_code_expires_at": expires_at,
                    "next_attempt_at": now + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS),
                    "attempt_count": 0,
                },
            )
            return
        if status.state == "authorized":
            expires_at = resource.device_code_expires_at
            if expires_at is not None and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if (
                resource.device_auth_status != "awaiting_user"
                or not resource.device_user_code_ciphertext
                or expires_at is None
                or expires_at <= now
            ):
                self._needs_reconciliation(claim, "activate")
                return
            try:
                if self.device_code_cipher is None:
                    raise DeviceCodeError("Device-code encryption is unavailable.")
                self.device_code_cipher.decrypt(resource.device_user_code_ciphertext, resource.id, claim.operation_id)
            except DeviceCodeError:
                self._needs_reconciliation(claim, "activate")
                return
            if status.observed_login is not None and (
                not isinstance(status.observed_login, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,254}", status.observed_login)
            ):
                self._needs_reconciliation(claim, "activate")
                return
            if status.observed_login is not None and status.observed_login.casefold() != owner.login.casefold():
                self._failed(
                    claim, "activate", "activation_identity_mismatch",
                    "The observed Copilot account differs from the applicant. Activation was stopped.",
                )
                return
            self._release(
                claim,
                {
                    "device_auth_status": "authorized",
                    "device_user_code_ciphertext": None,
                    "device_code_expires_at": None,
                    "operation_stage": "host_start",
                    "next_attempt_at": now,
                    "attempt_count": 0,
                },
                action="device_authorization_completed",
            )
            return
        if status.state not in ("failed", "expired", "cancelled"):
            self._needs_reconciliation(claim, "activate")
            return
        allowed_errors = {
            "credential_store_unavailable", "credential_storage_unverified",
            "plaintext_credential_detected", "plaintext_cleanup_failed", "device_code_not_received",
        }
        error_code = (
            status.error_code if status.state == "failed" and status.error_code in allowed_errors
            else f"device_authorization_{status.state}"
        )
        self._finish_device_flow(claim, status.state, error_code)

    def _finish_device_flow(self, claim: Claim, status: str, error_code: str) -> None:
        self._release(
            claim,
            {
                "provisioning_status": "failed",
                "device_auth_status": status,
                "device_user_code_ciphertext": None,
                "device_code_expires_at": None,
                "readiness_status": "not_ready",
                "operation_type": None,
                "operation_stage": "failed",
                "failed_operation_type": "activate",
                "next_attempt_at": None,
                "last_error_code": error_code,
                "user_error_message": "Device authorization did not complete. The Sandbox was retained.",
                "diagnostic_details": "The user may retry activation or stop the retained Sandbox.",
            },
            action="device_authorization_finished",
        )

    def _cancel_device_flow(self, claim: Claim, resource: SandboxResource, *, expired: bool = False) -> None:
        if not resource.azure_sandbox_id or self.device_flow is None:
            self._needs_reconciliation(claim, "activate")
            return
        if not self._write(claim, {"operation_stage": "device_cancel_in_flight"}):
            return
        try:
            self.device_flow.cancel(self.client, resource.azure_sandbox_id, claim.operation_id)
        except (AzureSandboxError, DeviceFlowError, AmbiguousOperationError):
            self._needs_reconciliation(claim, "activate")
            return
        status = "expired" if expired else "cancelled"
        self._finish_device_flow(claim, status, f"device_authorization_{status}")

    def _initialize(
        self, claim: Claim, resource: SandboxResource, owner: User, *, operation: str = "initialize"
    ) -> None:
        sandbox_id = resource.azure_sandbox_id
        if not sandbox_id or resource.lifecycle_status != "running":
            self._failed(claim, operation, "sandbox_not_running", "The Sandbox is not known to be running.")
            return
        try:
            status = self.client.get(sandbox_id)
        except AzureSandboxError:
            self._failed(claim, operation, "azure_read_failed", "The Sandbox state could not be read.")
            return
        if status.get("id") != sandbox_id or status.get("state") != "Running":
            self._failed(claim, operation, "sandbox_not_running", "The Sandbox is not running.")
            return
        if operation == "activate" and resource.device_auth_status not in ("authorized", "pat_ready"):
            self._failed(claim, operation, "copilot_authorization_required", "Copilot authorization is required.")
            return
        if not self._write(claim, {"operation_stage": "host_start_in_flight" if operation == "activate" else "initialize_in_flight"}):
            return
        try:
            initializer = self.pat_initializer if resource.device_auth_status == "pat_ready" else self.initializer
            if initializer is None:
                raise HostInitializationError("Host initialization is unavailable.")
            initializer(self.client, resource, owner)
        except AmbiguousOperationError:
            self._needs_reconciliation(claim, "initialize")
            return
        except AzureSandboxCommandError as exc:
            if resource.device_auth_status == "pat_ready" and exc.exit_code in (15, 17, 20, 21):
                self._needs_reconciliation(claim, "initialize")
            elif resource.device_auth_status == "pat_ready" and exc.exit_code == 18:
                self._failed(
                    claim, operation, "copilot_cli_version_unsupported",
                    "The Copilot CLI version could not be verified after checking for an update.",
                )
            else:
                self._failed(claim, operation, "host_initialization_failed", "Copilot host initialization failed.")
            return
        except (HostInitializationError, AzureSandboxError, ValueError):
            self._failed(claim, operation, "host_initialization_failed", "Copilot host initialization failed.")
            return
        authorization_valid = resource_authorization_is_valid()
        self._release(
            claim,
            {
                "provisioning_status": case(
                    (authorization_valid, "completed"), else_="awaiting_reauthorization"
                ),
                "lifecycle_status": "running",
                "readiness_status": case(
                    (authorization_valid, "manual_verification_required"), else_="not_ready"
                ),
                "operation_type": None,
                "operation_stage": None,
                "next_attempt_at": None,
                "last_error_code": case(
                    (authorization_valid, None), else_="copilot_authorization_required"
                ),
                "failed_operation_type": None,
                "user_error_message": case(
                    (authorization_valid, None), else_="Copilot reauthorization is required."
                ),
                "pat_activated_at": case(
                    (SandboxResource.device_auth_status == "pat_ready",
                     func.coalesce(SandboxResource.pat_activated_at, utcnow())),
                    else_=SandboxResource.pat_activated_at,
                ),
                "copilot_initialized_at": func.coalesce(SandboxResource.copilot_initialized_at, utcnow()),
            },
            action="host_initialization_finished",
        )

    def _lifecycle(self, claim: Claim, resource: SandboxResource, operation: str) -> None:
        sandbox_id = resource.azure_sandbox_id
        if not sandbox_id:
            self._failed(claim, operation, "sandbox_id_missing", "The Azure Sandbox identifier is missing.")
            return
        if not self._write(claim, {"operation_stage": f"{operation}_in_flight"}):
            return
        try:
            if operation == "stop":
                self.client.stop(sandbox_id)
                self._release(
                    claim,
                    {"operation_stage": "awaiting_stopped", "next_attempt_at": utcnow(), "attempt_count": 0},
                )
                return
            elif operation == "resume":
                response = self.client.resume(sandbox_id)
                if response.get("state") != "Running":
                    self._release(
                        claim,
                        {
                            "operation_stage": "awaiting_running",
                            "next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS),
                            "attempt_count": 0,
                        },
                    )
                    return
                values = self._resumed_values()
            else:
                self.client.delete(sandbox_id)
                values = {
                    "lifecycle_status": "deleted",
                    "readiness_status": "not_ready",
                    "operation_type": None,
                    "operation_stage": None,
                    "next_attempt_at": None,
                    "failed_operation_type": None,
                }
        except AmbiguousOperationError:
            self._needs_reconciliation(claim, operation)
            return
        except (AzureSandboxError, ValueError):
            self._failed(claim, operation, "azure_operation_failed", "Azure Sandbox operation failed.")
            return
        self._release(claim, values, action=f"{operation}_completed")

    @staticmethod
    def _stopped_values() -> dict:
        return {
            "lifecycle_status": "stopped",
            "readiness_status": "not_checked",
            "operation_type": None,
            "operation_stage": None,
            "next_attempt_at": None,
            "failed_operation_type": case(
                (SandboxResource.failed_operation_type == "stop", None),
                else_=SandboxResource.failed_operation_type,
            ),
            "last_error_code": case(
                (SandboxResource.provisioning_status == "completed", None),
                else_=SandboxResource.last_error_code,
            ),
            "user_error_message": case(
                (SandboxResource.provisioning_status == "completed", None),
                else_=SandboxResource.user_error_message,
            ),
            "diagnostic_details": case(
                (SandboxResource.provisioning_status == "completed", None),
                else_=SandboxResource.diagnostic_details,
            ),
        }

    @staticmethod
    def _resumed_values() -> dict:
        authorization_valid = resource_authorization_is_valid()
        return {
            "lifecycle_status": "running",
            "provisioning_status": case(
                (authorization_valid, SandboxResource.provisioning_status),
                else_="awaiting_reauthorization",
            ),
            "readiness_status": case(
                (and_(authorization_valid, SandboxResource.provisioning_status == "completed"),
                 "manual_verification_required"),
                else_="not_ready",
            ),
            "operation_type": None,
            "operation_stage": None,
            "next_attempt_at": None,
            "failed_operation_type": case(
                (SandboxResource.failed_operation_type == "resume", None),
                else_=SandboxResource.failed_operation_type,
            ),
            "last_error_code": case(
                (~authorization_valid, "copilot_authorization_required"),
                (SandboxResource.provisioning_status == "completed", None),
                else_=SandboxResource.last_error_code,
            ),
            "user_error_message": case(
                (~authorization_valid, "Copilot reauthorization is required."),
                (SandboxResource.provisioning_status == "completed", None),
                else_=SandboxResource.user_error_message,
            ),
            "diagnostic_details": case(
                (SandboxResource.provisioning_status == "completed", None),
                else_=SandboxResource.diagnostic_details,
            ),
        }

    def _check_lifecycle_state(self, claim: Claim, resource: SandboxResource, operation: str) -> None:
        if not resource.azure_sandbox_id:
            self._needs_reconciliation(claim, operation)
            return
        try:
            status = self.client.get(resource.azure_sandbox_id)
        except AzureSandboxError:
            LOG.warning("Could not read Azure Sandbox state while confirming %s", operation)
            status = {}
        target_state = "Stopped" if operation == "stop" else "Running"
        if status.get("state") == target_state:
            values = self._stopped_values() if operation == "stop" else self._resumed_values()
            self._release(claim, values, action=f"{operation}_completed")
        elif resource.attempt_count >= MAX_STATE_POLLS:
            self._needs_reconciliation(claim, operation)
        else:
            self._release(claim, {"next_attempt_at": utcnow() + timedelta(seconds=STATE_POLL_INTERVAL_SECONDS)})


def initialize_pat_host(client: SandboxClient, resource: SandboxResource, _owner: User) -> None:
    if not resource.azure_sandbox_id:
        raise HostInitializationError("Sandbox ID is missing.")
    start_pat_host(client, resource.azure_sandbox_id, resource.id, resource.environment_name)


def main() -> None:
    from .aca_readiness import Readiness, enabled as readiness_enabled
    from .aca_release_gate import activity, enabled, verify_gate

    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--healthcheck", action="store_true")
    mode.add_argument("--check-azure", action="store_true")
    args = parser.parse_args()
    if args.healthcheck:
        if not HEARTBEAT_PATH.is_file() or time.time() - HEARTBEAT_PATH.stat().st_mtime > 30:
            raise SystemExit(1)
        return

    if args.check_azure:
        logging.getLogger("azure.identity").setLevel(logging.CRITICAL)
        try:
            create_client_from_env().check_read_access()
        except (KeyError, ValueError):
            raise SystemExit("Azure configuration is invalid or incomplete; check the required settings.") from None
        except AzureSandboxAuthenticationError:
            raise SystemExit("Azure identity authentication failed; check the service identity configuration.") from None
        except AzureSandboxAccessDenied:
            raise SystemExit(
                "Azure Sandbox data-plane access was denied (HTTP 403). Check the target Group, identity, "
                "permissions and policies; this response alone does not identify the cause."
            ) from None
        except AzureSandboxHttpError as error:
            raise SystemExit(f"Azure read-only check returned HTTP {error.status_code}.") from None
        except AzureSandboxError:
            raise SystemExit("Azure read-only check failed; check connectivity and the API response.") from None
        print("Azure Sandbox data-plane read succeeded. Create, execute and other permissions remain unverified.")
        return

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = normalize_settings(os.environ)
        validate_azure(settings)
    except ConfigurationError as error:
        raise SystemExit(str(error)) from None
    database_url = settings.get("DATABASE_URL")
    disk_name = settings.get("AZURE_SANDBOX_DISK_IMAGE")
    if not database_url or not disk_name:
        raise SystemExit("DATABASE_URL and AZURE_SANDBOX_DISK_IMAGE are required.")
    image_public = settings["AZURE_SANDBOX_DISK_IMAGE_PUBLIC"]
    idle_seconds = int(settings["AZURE_SANDBOX_IDLE_SECONDS"])
    engine = create_engine(
        database_url, pool_pre_ping=True, hide_parameters=True,
        connect_args=database_connect_args(database_url),
    )
    require_current_schema(engine)
    client = create_client_from_env()
    try:
        code_cipher = DeviceCodeCipher(os.environ["DEVICE_CODE_KEY"]) if os.environ.get("DEVICE_CODE_KEY") else None
    except DeviceCodeError:
        raise SystemExit("DEVICE_CODE_KEY is invalid.") from None
    try:
        wechat_cipher = WechatQrCipher(settings["WECHAT_QR_KEY"]) if settings.get("WECHAT_QR_KEY") else None
    except WechatCodeError:
        raise SystemExit("WECHAT_QR_KEY is invalid.") from None
    if settings.get("WECHAT_QR_KEY") and settings["WECHAT_QR_KEY"] == settings.get("DEVICE_CODE_KEY"):
        raise SystemExit("WECHAT_QR_KEY must be independent of DEVICE_CODE_KEY.")
    if settings["WECHAT_BINDING_AVAILABLE"] == "true" and wechat_cipher is None:
        raise SystemExit("WECHAT_QR_KEY is required when WeChat binding is enabled.")
    worker = SandboxWorker(
        engine, client, disk_name=disk_name, worker_id=f"{socket.gethostname()}-{uuid4()}",
        pat_initializer=initialize_pat_host,
        device_code_cipher=code_cipher,
        disk_image_is_public=image_public == "true",
        cpu=settings.get("AZURE_SANDBOX_CPU"),
        memory=settings.get("AZURE_SANDBOX_MEMORY"),
        auto_suspend_seconds=idle_seconds,
        diagnostic_resource_id=os.environ.get("AZURE_CREATE_DIAGNOSTIC_RESOURCE_ID") or None,
        wechat_cipher=wechat_cipher,
        wechat_available=settings["WECHAT_BINDING_AVAILABLE"] == "true" and settings["APPROVAL_ONLY"] != "true",
        keepalive_enabled=settings["CONDITIONAL_KEEPALIVE_ENABLED"] == "true",
    )
    required = enabled()
    if required:
        verify_gate(engine)
    readiness = Readiness() if required or readiness_enabled() else None
    failures = 0
    while True:
        try:
            HEARTBEAT_PATH.touch()
            with activity(engine, "worker", required) as allowed:
                if readiness:
                    readiness.working()
                worked = allowed and worker.run_once()
            if readiness:
                readiness.healthy()
            failures = 0
            if not worked:
                time.sleep(2)
        except SQLAlchemyError:
            if readiness:
                readiness.failed()
            failures += 1
            LOG.error("Worker database operation failed (%s of 5)", failures)
            if failures >= 5:
                raise SystemExit("Worker stopped after repeated database failures.")
            time.sleep(min(failures * 2, 10))


if __name__ == "__main__":
    main()
