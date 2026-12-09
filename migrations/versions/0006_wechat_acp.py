"""Preserve instance reservations independently of visible WeChat bindings."""

from alembic import op
import sqlalchemy as sa

revision = "0006_wechat_acp"
down_revision = "0005_pat_renewal"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sandbox_resources", sa.Column("copilot_initialized_at", sa.DateTime(timezone=True)))
    resources = sa.table("sandbox_resources", sa.column("id"), sa.column("request_id"),
                         sa.column("azure_sandbox_id"), sa.column("copilot_initialized_at"))
    requests = sa.table("sandbox_requests", sa.column("id"), sa.column("sandbox_type"))
    events = sa.table("audit_events", sa.column("target_type"), sa.column("target_id"),
                      sa.column("action"), sa.column("created_at"))
    initialized = sa.select(sa.func.min(events.c.created_at)).where(
        events.c.target_type == "resource", events.c.target_id == resources.c.id,
        events.c.action == "host_initialization_finished",
    ).scalar_subquery()
    op.execute(resources.update().where(
        sa.func.length(sa.func.trim(resources.c.azure_sandbox_id)) > 0,
        sa.exists(sa.select(requests.c.id).where(
            requests.c.id == resources.c.request_id, requests.c.sandbox_type == "copilot",
        )),
    ).values(copilot_initialized_at=initialized))
    op.create_table(
        "wechat_instances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("resource_id", sa.String(36), sa.ForeignKey("sandbox_resources.id"), nullable=False),
        sa.Column("azure_sandbox_id", sa.String(255), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("instance_name", sa.String(100), nullable=False),
        sa.Column("name_key", sa.String(100), nullable=False),
        sa.Column("runtime_instance", sa.String(34), nullable=False, unique=True),
        sa.Column("create_key", sa.String(36), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("remote_operation_id", sa.String(36), nullable=False, unique=True),
        sa.Column("stage", sa.String(40), nullable=False),
        sa.Column("task_generation", sa.Integer(), nullable=False),
        sa.Column("resource_step_operation_id", sa.String(36)),
        sa.Column("reconcile_deadline", sa.DateTime(timezone=True)),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("lease_owner", sa.String(100)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("login_status", sa.String(24), nullable=False),
        sa.Column("process_status", sa.String(24), nullable=False),
        sa.Column("last_observed_at", sa.DateTime(timezone=True)),
        sa.Column("login_confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("qr_ciphertext", sa.Text()),
        sa.Column("qr_generation", sa.Integer(), nullable=False),
        sa.Column("qr_valid_until", sa.DateTime(timezone=True)),
        sa.Column("login_deadline", sa.DateTime(timezone=True)),
        sa.Column("onboarding_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("runtime_release_id", sa.String(100)),
        sa.Column("adapter_protocol", sa.Integer()),
        sa.Column("last_error_code", sa.String(80)),
        sa.Column("outcome_status", sa.String(24), nullable=False),
        sa.Column("detached_at", sa.DateTime(timezone=True)),
        sa.Column("detached_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("resource_id", "name_key", name="uq_wechat_instance_name"),
        sa.UniqueConstraint("resource_id", "create_key", name="uq_wechat_create_key"),
    )
    op.create_index("ix_wechat_instances_claim", "wechat_instances", ["stage", "next_attempt_at", "lease_expires_at"])
    op.create_index("ix_wechat_instances_resource", "wechat_instances", ["resource_id", "created_at"])
    op.create_table(
        "wechat_bindings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("resource_id", sa.String(36), sa.ForeignKey("sandbox_resources.id"), nullable=False),
        sa.Column("instance_id", sa.String(36), sa.ForeignKey("wechat_instances.id"), nullable=False, unique=True),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("resource_id", "slot", name="uq_wechat_binding_slot"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM wechat_instances")):
        raise RuntimeError("WeChat reservations exist; export and reconcile them before an approved downgrade.")
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM sandbox_resources WHERE operation_type LIKE 'wechat_%'")):
        raise RuntimeError("WeChat steps are still in flight.")
    op.drop_table("wechat_bindings")
    op.drop_table("wechat_instances")
    op.drop_column("sandbox_resources", "copilot_initialized_at")
