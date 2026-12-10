from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    github_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    login: Mapped[str] = mapped_column(String(255), nullable=False)
    admin_binding_login: Mapped[str | None] = mapped_column(String(255), unique=True)
    session_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    copilot_auth_status: Mapped[str] = mapped_column(String(30), default="not_verified", nullable=False)
    copilot_subject_id: Mapped[int | None] = mapped_column(BigInteger)
    copilot_auth_type: Mapped[str | None] = mapped_column(String(30))
    copilot_token_ciphertext: Mapped[str | None] = mapped_column(Text)
    copilot_token_key_version: Mapped[str | None] = mapped_column(String(50))
    copilot_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    copilot_token_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    @property
    def copilot_authorized(self) -> bool:
        return self.copilot_auth_status == "valid" and self.copilot_subject_id == self.github_id

    @copilot_authorized.setter
    def copilot_authorized(self, value: bool) -> None:
        self.copilot_auth_status = "valid" if value else "not_verified"
        self.copilot_subject_id = self.github_id if value else None


class SandboxRequest(Base):
    __tablename__ = "sandbox_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    sandbox_type: Mapped[str] = mapped_column(String(20), default="copilot", nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    environment_name: Mapped[str | None] = mapped_column(String(100), unique=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    owner: Mapped[User] = relationship(foreign_keys=[user_id])
    resource: Mapped["SandboxResource | None"] = relationship(back_populates="application", uselist=False)

    @property
    def delivery_status(self) -> str | None:
        return self.resource.provisioning_status if self.resource else None

    @property
    def delivery_message(self) -> str | None:
        return self.resource.user_error_message if self.resource else None


class SandboxResource(Base):
    __tablename__ = "sandbox_resources"
    __table_args__ = (
        Index("ix_sandbox_resources_claim", "operation_type", "next_attempt_at", "lease_expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    request_id: Mapped[int] = mapped_column(ForeignKey("sandbox_requests.id"), nullable=False, unique=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    environment_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    azure_sandbox_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    provisioning_status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    lifecycle_status: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    readiness_status: Mapped[str] = mapped_column(String(40), nullable=False, default="not_checked")
    device_auth_status: Mapped[str] = mapped_column(String(30), nullable=False, default="legacy", server_default="legacy")
    device_user_code_ciphertext: Mapped[str | None] = mapped_column(Text)
    device_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    operation_type: Mapped[str | None] = mapped_column(String(30))
    operation_stage: Mapped[str | None] = mapped_column(String(40))
    operation_id: Mapped[str | None] = mapped_column(String(36))
    reconciliation_candidate_id: Mapped[str | None] = mapped_column(String(255))
    reconciliation_source_operation_id: Mapped[str | None] = mapped_column(String(36))
    failed_operation_type: Mapped[str | None] = mapped_column(String(30))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(100))
    user_error_message: Mapped[str | None] = mapped_column(Text)
    diagnostic_details: Mapped[str | None] = mapped_column(Text)
    credential_version: Mapped[str | None] = mapped_column(String(50))
    credential_injected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pat_credential_name: Mapped[str | None] = mapped_column(String(100))
    pat_activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    copilot_initialized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pat_update_status: Mapped[str] = mapped_column(String(20), default="not_started", server_default="not_started", nullable=False)
    pat_verification_status: Mapped[str] = mapped_column(String(20), default="not_run", server_default="not_run", nullable=False)
    pat_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pat_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_readiness_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    manual_readiness_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    application: Mapped[SandboxRequest] = relationship(back_populates="resource")
    owner: Mapped[User] = relationship(foreign_keys=[owner_user_id])


class SandboxKeepaliveRules(Base):
    __tablename__ = "sandbox_keepalive_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    rules: Mapped[list[dict[str, str | bool]]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SandboxConditionalKeepalive(Base):
    __tablename__ = "sandbox_conditional_keepalives"
    __table_args__ = (Index("ix_keepalive_due", "status", "next_check_at", "lease_expires_at"),)

    resource_id: Mapped[str] = mapped_column(ForeignKey("sandbox_resources.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    configured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    enabled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outcome: Mapped[str | None] = mapped_column(String(40))
    last_matched_host: Mapped[str | None] = mapped_column(String(253))
    last_decision: Mapped[str | None] = mapped_column(String(10))
    last_command_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_command_outcome: Mapped[str | None] = mapped_column(String(20))
    last_error_code: Mapped[str | None] = mapped_column(String(50))


class SandboxKeepaliveAttempt(Base):
    __tablename__ = "sandbox_keepalive_attempts"
    __table_args__ = (
        Index("ix_keepalive_attempts_time", "recorded_at", "id"),
        Index("ix_keepalive_attempts_resource_time", "resource_id", "recorded_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    cycle_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sandbox_id_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    request_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(50))
    matched_host: Mapped[str | None] = mapped_column(String(253))
    decision_type: Mapped[str | None] = mapped_column(String(10))
    rule_version: Mapped[int | None] = mapped_column(Integer)


class WechatInstance(Base):
    __tablename__ = "wechat_instances"
    __table_args__ = (
        UniqueConstraint("resource_id", "name_key", name="uq_wechat_instance_name"),
        UniqueConstraint("resource_id", "create_key", name="uq_wechat_create_key"),
        Index("ix_wechat_instances_claim", "stage", "next_attempt_at", "lease_expires_at"),
        Index("ix_wechat_instances_resource", "resource_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    resource_id: Mapped[str] = mapped_column(ForeignKey("sandbox_resources.id"), nullable=False)
    azure_sandbox_id: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    instance_name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_key: Mapped[str] = mapped_column(String(100), nullable=False)
    runtime_instance: Mapped[str] = mapped_column(String(34), nullable=False, unique=True)
    create_key: Mapped[str] = mapped_column(String(36), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    remote_operation_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    # NULL denotes a pre-attempt (legacy) record.
    current_attempt_id: Mapped[str | None] = mapped_column(String(36))
    stage: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    task_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    resource_step_operation_id: Mapped[str | None] = mapped_column(String(36))
    reconcile_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    login_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")
    process_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_observed")
    last_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    login_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    qr_ciphertext: Mapped[str | None] = mapped_column(Text)
    qr_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qr_valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    login_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    onboarding_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    runtime_release_id: Mapped[str | None] = mapped_column(String(100))
    adapter_protocol: Mapped[int | None] = mapped_column(Integer)
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    outcome_status: Mapped[str] = mapped_column(String(24), nullable=False, default="accepted")
    detached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detached_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class WechatLoginAttempt(Base):
    __tablename__ = "wechat_login_attempts"
    __table_args__ = (
    UniqueConstraint("instance_id", "retry_key", name="uq_wechat_retry_key"),
    UniqueConstraint("previous_attempt_id", name="uq_wechat_previous_attempt"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(ForeignKey("wechat_instances.id"), nullable=False)
    previous_attempt_id: Mapped[str | None] = mapped_column(String(36))
    retry_key: Mapped[str | None] = mapped_column(String(36))
    release_id: Mapped[str] = mapped_column(String(100), nullable=False)
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    onboarding_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retryable_timeout: Mapped[bool] = mapped_column(nullable=False, default=False)
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    last_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WechatBinding(Base):
    __tablename__ = "wechat_bindings"
    __table_args__ = (UniqueConstraint("resource_id", "slot", name="uq_wechat_binding_slot"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("sandbox_resources.id"), nullable=False)
    instance_id: Mapped[str] = mapped_column(ForeignKey("wechat_instances.id"), nullable=False, unique=True)
    slot: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditEntry(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("sandbox_requests.id"))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    target_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    safe_metadata: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    actor: Mapped[User | None] = relationship()
