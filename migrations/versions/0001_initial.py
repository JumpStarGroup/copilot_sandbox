"""Initial Sandbox portal schema."""

from alembic import op
import sqlalchemy as sa


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("github_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("login", sa.String(255), nullable=False),
        sa.Column("admin_binding_login", sa.String(255), unique=True),
        sa.Column("session_version", sa.Integer(), nullable=False),
        sa.Column("copilot_auth_status", sa.String(30), nullable=False),
        sa.Column("copilot_subject_id", sa.BigInteger()),
        sa.Column("copilot_auth_type", sa.String(30)),
        sa.Column("copilot_token_ciphertext", sa.Text()),
        sa.Column("copilot_token_key_version", sa.String(50)),
        sa.Column("copilot_token_expires_at", sa.DateTime(timezone=True)),
        sa.Column("copilot_token_verified_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "sandbox_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("sandbox_type", sa.String(20), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("environment_name", sa.String(100), unique=True),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sandbox_requests_user_id", "sandbox_requests", ["user_id"])
    op.create_index("ix_sandbox_requests_status", "sandbox_requests", ["status"])
    op.create_table(
        "sandbox_resources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("request_id", sa.Integer(), sa.ForeignKey("sandbox_requests.id"), nullable=False, unique=True),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("environment_name", sa.String(100), nullable=False, unique=True),
        sa.Column("azure_sandbox_id", sa.String(255), unique=True),
        sa.Column("provisioning_status", sa.String(40), nullable=False),
        sa.Column("lifecycle_status", sa.String(30), nullable=False),
        sa.Column("readiness_status", sa.String(40), nullable=False),
        sa.Column("operation_type", sa.String(30)),
        sa.Column("operation_stage", sa.String(40)),
        sa.Column("operation_id", sa.String(36)),
        sa.Column("failed_operation_type", sa.String(30)),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("lease_owner", sa.String(100)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("last_error_code", sa.String(100)),
        sa.Column("user_error_message", sa.Text()),
        sa.Column("diagnostic_details", sa.Text()),
        sa.Column("credential_version", sa.String(50)),
        sa.Column("credential_injected_at", sa.DateTime(timezone=True)),
        sa.Column("manual_readiness_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("manual_readiness_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sandbox_resources_owner_user_id", "sandbox_resources", ["owner_user_id"])
    op.create_index(
        "ix_sandbox_resources_claim",
        "sandbox_resources",
        ["operation_type", "next_attempt_at", "lease_expires_at"],
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Integer(), sa.ForeignKey("sandbox_requests.id")),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("target_type", sa.String(30), nullable=False),
        sa.Column("target_id", sa.String(100), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("safe_metadata", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_target_id", "audit_events", ["target_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])


def downgrade():
    op.drop_table("audit_events")
    op.drop_table("sandbox_resources")
    op.drop_table("sandbox_requests")
    op.drop_table("users")
