from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text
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
