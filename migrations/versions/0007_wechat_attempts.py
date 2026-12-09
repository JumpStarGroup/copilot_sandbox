"""Track individual WeChat login attempts without changing legacy identities."""

from alembic import op
import sqlalchemy as sa

revision = "0007_wechat_attempts"
down_revision = "0006_wechat_acp"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    if conn.scalar(sa.text(
        "SELECT COUNT(*) FROM wechat_instances WHERE stage IN "
        "('queued','preflight','setup_dispatched','setup_wait','start_dispatched','awaiting_scan','reconciling') "
        "OR resource_step_operation_id IS NOT NULL"
    )) or conn.scalar(sa.text(
        "SELECT COUNT(*) FROM sandbox_resources WHERE operation_type LIKE 'wechat!_%' ESCAPE '!'"
    )):
        raise RuntimeError("Drain or reconcile in-flight WeChat operations before upgrading.")

    op.add_column("wechat_instances", sa.Column("current_attempt_id", sa.String(36)))
    op.create_table(
        "wechat_login_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("instance_id", sa.String(36), sa.ForeignKey("wechat_instances.id"), nullable=False),
        sa.Column("previous_attempt_id", sa.String(36)),
        sa.Column("retry_key", sa.String(36)),
        sa.Column("release_id", sa.String(100), nullable=False),
        sa.Column("stage", sa.String(40), nullable=False),
        sa.Column("onboarding_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retryable_timeout", sa.Boolean(), nullable=False),
        sa.Column("last_error_code", sa.String(80)),
        sa.Column("last_observed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("instance_id", "retry_key", name="uq_wechat_retry_key"),
        sa.UniqueConstraint("previous_attempt_id", name="uq_wechat_previous_attempt"),
    )
    # Legacy QR cannot be tied to a current login attempt after cutover.
    op.execute(sa.text("UPDATE wechat_instances SET qr_ciphertext=NULL, qr_valid_until=NULL"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM wechat_login_attempts")):
        raise RuntimeError("WeChat login attempts exist; preserve the schema and reconcile before rollback.")
    op.drop_table("wechat_login_attempts")
    with op.batch_alter_table("wechat_instances") as batch:
        batch.drop_column("current_attempt_id")
