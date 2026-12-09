"""Finite onboarding jobs sharing the existing resource operation slot."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .azure_sandboxes import AzureSandboxError, AzureSandboxHttpError
from .models import SandboxResource, WechatBinding, WechatInstance, WechatLoginAttempt, utcnow
from .wechat_codes import WechatCodeError, aware
from .wechat_runtime import WechatRuntime, WechatRuntimeError, runtime_assets
from .wechat_service import ACTIVE_STAGES

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class WechatClaim:
    instance_id: str
    resource_id: str
    step_id: str
    generation: int
    action: str
    attempt_id: str


class WechatWorker:
    def __init__(self, engine, client, *, worker_id, cipher, available=False, runtime=None, lease_seconds=120):
        self.engine = engine
        self.client = client
        self.worker_id = worker_id
        self.cipher = cipher
        self.available = available
        self.runtime = runtime or WechatRuntime()
        self.lease_seconds = lease_seconds

    def claim(self):
        now = utcnow()
        with Session(self.engine) as session:
            candidate = session.execute(select(WechatInstance.id, WechatInstance.resource_id).where(
                WechatInstance.current_attempt_id.is_not(None),
                WechatInstance.stage.in_(ACTIVE_STAGES),
                or_(WechatInstance.next_attempt_at.is_(None), WechatInstance.next_attempt_at <= now),
                or_(WechatInstance.lease_expires_at.is_(None), WechatInstance.lease_expires_at <= now),
            ).order_by(WechatInstance.created_at).limit(1)).first()
            if candidate is None:
                return None
            iid, rid = candidate
            resource = session.scalar(select(SandboxResource).where(SandboxResource.id == rid).with_for_update())
            item = session.scalar(select(WechatInstance).where(WechatInstance.id == iid).with_for_update())
            if item.stage not in ACTIVE_STAGES or (item.lease_expires_at and aware(item.lease_expires_at) > now):
                return None
            recovering = bool(resource.operation_type and resource.operation_type.startswith("wechat_")
                              and resource.operation_id == item.resource_step_operation_id
                              and resource.lease_expires_at and aware(resource.lease_expires_at) <= now)
            if resource.operation_type and not recovering:
                # Do not let a busy oldest instance starve onboarding on other resources.
                item.next_attempt_at = now + timedelta(seconds=5)
                session.commit()
                return None
            action = "inspect"
            if not recovering and item.stage == "queued":
                action = "setup"
            elif not recovering and item.stage == "preflight":
                action = "start"
            step_id = str(uuid4())
            resource_values = {
                "operation_type": f"wechat_{'observe' if action == 'inspect' else action}",
                "operation_id": step_id, "operation_stage": "dispatched",
                "lease_owner": self.worker_id, "lease_expires_at": now + timedelta(seconds=self.lease_seconds),
            }
            available_resource = (SandboxResource.operation_id == resource.operation_id) if recovering else SandboxResource.operation_type.is_(None)
            won = session.execute(update(SandboxResource).where(
                SandboxResource.id == rid, available_resource,
            ).values(**resource_values).execution_options(synchronize_session=False))
            if won.rowcount != 1:
                session.rollback()
                return None
            generation = item.task_generation + 1
            won = session.execute(update(WechatInstance).where(
                WechatInstance.id == iid, WechatInstance.task_generation == item.task_generation,
                WechatInstance.current_attempt_id == item.current_attempt_id,
                or_(WechatInstance.lease_expires_at.is_(None), WechatInstance.lease_expires_at <= now),
            ).values(task_generation=generation, lease_owner=self.worker_id,
                     lease_expires_at=now + timedelta(seconds=self.lease_seconds),
                     resource_step_operation_id=step_id, attempt_count=WechatInstance.attempt_count + 1)
                .execution_options(synchronize_session=False))
            if won.rowcount != 1:
                session.rollback()
                return None
            claim = WechatClaim(iid, rid, step_id, generation, action, item.current_attempt_id)
            session.commit()
            return claim

    def write(self, claim, values):
        now = utcnow()
        with Session(self.engine) as session:
            resource = session.scalar(select(SandboxResource).where(
                SandboxResource.id == claim.resource_id).with_for_update())
            item = session.scalar(select(WechatInstance).where(
                WechatInstance.id == claim.instance_id).with_for_update())
            if (
                item.task_generation != claim.generation or item.lease_owner != self.worker_id
                or item.current_attempt_id != claim.attempt_id
                or not item.lease_expires_at or aware(item.lease_expires_at) <= now
                or resource.operation_id != claim.step_id or resource.lease_owner != self.worker_id
                or not resource.lease_expires_at or aware(resource.lease_expires_at) <= now
            ):
                LOG.warning("WeChat operation lease was lost; result was not applied")
                return False
            attempt = session.scalar(select(WechatLoginAttempt).where(
                WechatLoginAttempt.id == claim.attempt_id, WechatLoginAttempt.instance_id == item.id).with_for_update())
            if attempt is None:
                raise RuntimeError("WeChat operation lost its persisted login attempt.")
            if item.detached_at or session.get(WechatBinding, item.id) is None:
                values.update(stage="abandoned", qr_ciphertext=None, qr_valid_until=None, next_attempt_at=None)
            attempt.retryable_timeout = values.pop("retryable_timeout", False) and values["stage"] == "expired"
            if item.login_confirmed_at:
                values["login_status"] = "confirmed"
                values.pop("login_confirmed_at", None)
            for key in ("stage", "last_error_code", "last_observed_at"):
                if key in values:
                    setattr(attempt, key, values[key])
            for key, value in values.items():
                setattr(item, key, value)
            item.lease_owner = None
            item.lease_expires_at = None
            item.resource_step_operation_id = None
            item.updated_at = now
            if item.stage != "reconciling":
                item.reconcile_deadline = None
            resource.operation_type = None
            resource.operation_stage = None
            resource.lease_owner = None
            resource.lease_expires_at = None
            resource.next_attempt_at = None
            session.commit()
            return True

    def terminal(self, claim, code, *, stage="outcome_unknown"):
        self.write(claim, {
            "stage": stage, "outcome_status": "unknown" if stage == "outcome_unknown" else stage,
            "last_error_code": code, "login_status": (
                "unknown" if stage == "outcome_unknown" else "expired" if stage == "expired" else "failed"),
            "process_status": "unknown", "qr_ciphertext": None, "qr_valid_until": None, "next_attempt_at": None,
        })

    def run_once(self):
        claim = self.claim()
        if claim is None:
            return False
        with Session(self.engine) as session:
            item = session.get(WechatInstance, claim.instance_id)
            resource = session.get(SandboxResource, claim.resource_id)
            attempt = session.get(WechatLoginAttempt, claim.attempt_id)
            if attempt is None or attempt.instance_id != item.id:
                raise RuntimeError("WeChat operation has no matching login attempt.")
            if item.detached_at:
                self.terminal(claim, "record_removed", stage="abandoned")
                return True
            deadline = item.reconcile_deadline if item.stage == "reconciling" else item.onboarding_deadline
            if not deadline or aware(deadline) <= utcnow():
                self.terminal(claim, "onboarding_expired")
                return True
            if attempt.release_id != runtime_assets()[2]:
                self.terminal(claim, "wechat_release_unavailable")
                return True
            if claim.action in ("setup", "start") and (not self.available or self.cipher is None):
                self.terminal(claim, "feature_disabled", stage="abandoned")
                return True
            if not resource.azure_sandbox_id or resource.azure_sandbox_id != item.azure_sandbox_id:
                self.terminal(claim, "sandbox_identity_mismatch")
                return True
            if resource.lifecycle_status != "running":
                self.terminal(claim, "sandbox_resume_required")
                return True
            try:
                current = self.client.get(item.azure_sandbox_id)
            except AzureSandboxError as error:
                LOG.warning(
                    "WeChat Azure state read failed: instance=%s action=%s error_type=%s http_status=%s",
                    item.id, claim.action, type(error).__name__,
                    error.status_code if isinstance(error, AzureSandboxHttpError) else None,
                )
                self.terminal(claim, "azure_read_failed")
                return True
            if current.get("id") != item.azure_sandbox_id or current.get("state") != "Running":
                self.terminal(claim, "sandbox_resume_required")
                return True
            if claim.action in ("setup", "start"):
                # Persist dispatch before the remote call. Recovery only inspects the same operation.
                changed = session.execute(update(WechatInstance).where(
                    WechatInstance.id == item.id, WechatInstance.task_generation == claim.generation,
                    WechatInstance.current_attempt_id == claim.attempt_id,
                    WechatInstance.lease_owner == self.worker_id, WechatInstance.detached_at.is_(None),
                    WechatInstance.lease_expires_at > utcnow(),
                ).values(stage=f"{claim.action}_dispatched").execution_options(synchronize_session=False))
                if changed.rowcount != 1:
                    session.rollback()
                    self.terminal(claim, "record_removed", stage="abandoned")
                    return True
                attempt.stage = f"{claim.action}_dispatched"
                session.commit()
            try:
                result = self.runtime.execute(self.client, resource, item, claim.action, attempt=attempt)
                values = self.observation(item, result)
            except (AzureSandboxError, WechatRuntimeError, WechatCodeError, ValueError, OverflowError):
                self.terminal(claim, "runtime_outcome_unknown")
                return True
        self.write(claim, values)
        return True

    def observation(self, item, result):
        now = utcnow()
        outcome = result["outcome"]
        stage = {
            "setup_started": "setup_wait", "setup_wait": "setup_wait", "setup_ready": "preflight",
            "starting": "awaiting_scan", "awaiting_scan": "awaiting_scan", "login_confirmed": "login_confirmed",
            "failed": "failed", "expired": "expired", "not_found": "outcome_unknown",
        }[outcome]
        # A read-only reconciliation must never progress into a new start.
        if (item.stage == "reconciling" and stage in ACTIVE_STAGES) or (
            stage == "preflight" and item.stage not in ("queued", "setup_dispatched", "setup_wait")
        ):
            stage = "outcome_unknown"
        terminal = stage not in ACTIVE_STAGES
        values = {
            "stage": stage, "outcome_status": "unknown" if stage == "outcome_unknown" else outcome,
            "last_error_code": result.get("error_code", "runtime_not_found" if outcome == "not_found" else None),
            "last_observed_at": now, "qr_ciphertext": None, "qr_valid_until": None,
            "next_attempt_at": None if terminal else now + timedelta(seconds=5),
            "adapter_protocol": 1, "retryable_timeout": result.get("retryable_timeout") is True,
        }
        if "process_status" in result:
            values["process_status"] = result["process_status"]
        if "login_status" in result:
            values["login_status"] = result["login_status"]
        elif outcome in ("failed", "expired"):
            values["login_status"] = outcome
        if result.get("login_deadline"):
            login_deadline = datetime.fromtimestamp(result["login_deadline"], timezone.utc)
            if login_deadline > aware(item.onboarding_deadline) or login_deadline > now + timedelta(minutes=5, seconds=10):
                raise WechatRuntimeError("Invalid login deadline.")
            values["login_deadline"] = login_deadline
        if result.get("login_confirmed_at"):
            confirmed = datetime.fromtimestamp(result["login_confirmed_at"], timezone.utc)
            if not aware(item.created_at) <= confirmed <= now + timedelta(seconds=5):
                raise WechatRuntimeError("Invalid login confirmation time.")
            values["login_confirmed_at"] = confirmed
        generation = result.get("qr_generation", item.qr_generation)
        if generation < item.qr_generation:
            raise WechatRuntimeError("Stale QR generation.")
        values["qr_generation"] = generation
        if result.get("qr_payload") and not terminal:
            until = datetime.fromtimestamp(result["valid_until"], timezone.utc)
            if (until > values["login_deadline"] or until > now + timedelta(seconds=60)
                    or values["login_deadline"] > now + timedelta(minutes=5)):
                raise WechatRuntimeError("Invalid QR validity.")
            # MySQL DATETIME stores whole seconds; authenticate the persisted deadline.
            until = until.replace(microsecond=0)
            if until > now and self.cipher is not None:
                values["qr_ciphertext"] = self.cipher.encrypt(
                    result["qr_payload"], item.resource_id, item.id, item.current_attempt_id, generation, until)
                values["qr_valid_until"] = until
        if stage == "outcome_unknown":
            values.update(login_status="unknown", process_status="unknown")
        return values
