"""Add per-Sandbox conditional keepalive schedules and dispatch history."""

from alembic import op
import sqlalchemy as sa

revision = "0008_conditional_keepalive"
down_revision = "0007_wechat_attempts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sandbox_conditional_keepalives",
        sa.Column("resource_id", sa.String(36), sa.ForeignKey("sandbox_resources.id"), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True)),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("configured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_owner", sa.String(100)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("last_check_at", sa.DateTime(timezone=True)),
        sa.Column("last_outcome", sa.String(40)),
        sa.Column("last_matched_host", sa.String(100)),
        sa.Column("last_decision", sa.String(10)),
        sa.Column("last_command_at", sa.DateTime(timezone=True)),
        sa.Column("last_command_outcome", sa.String(20)),
        sa.Column("last_error_code", sa.String(50)),
    )
    op.create_index("ix_keepalive_due", "sandbox_conditional_keepalives",
                    ["status", "next_check_at", "lease_expires_at"])
    op.create_table(
        "sandbox_keepalive_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("cycle_id", sa.String(36), nullable=False, unique=True),
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("sandbox_id_snapshot", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("request_started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_code", sa.String(50)),
        sa.Column("matched_host", sa.String(100)),
        sa.Column("decision_type", sa.String(10)),
    )
    op.create_index("ix_keepalive_attempts_time", "sandbox_keepalive_attempts", ["recorded_at", "id"])
    op.create_index("ix_keepalive_attempts_resource_time", "sandbox_keepalive_attempts",
                    ["resource_id", "recorded_at", "id"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM sandbox_keepalive_attempts")):
        raise RuntimeError("Keepalive attempts exist; retain history before downgrading.")
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM sandbox_conditional_keepalives")):
        raise RuntimeError("Keepalive plans exist; disable and reconcile them before downgrading.")
    op.drop_index("ix_keepalive_attempts_resource_time", "sandbox_keepalive_attempts")
    op.drop_index("ix_keepalive_attempts_time", "sandbox_keepalive_attempts")
    op.drop_table("sandbox_keepalive_attempts")
    op.drop_index("ix_keepalive_due", "sandbox_conditional_keepalives")
    op.drop_table("sandbox_conditional_keepalives")
