"""Track per-Sandbox device authorization without storing an OAuth token."""

from alembic import op
import sqlalchemy as sa


revision = "0003_device_activation"
down_revision = "0002_create_reconciliation"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "sandbox_resources",
        sa.Column("device_auth_status", sa.String(30), nullable=False, server_default="legacy"),
    )
    op.add_column("sandbox_resources", sa.Column("device_user_code_ciphertext", sa.Text()))
    op.add_column("sandbox_resources", sa.Column("device_code_expires_at", sa.DateTime(timezone=True)))
    resources = sa.table(
        "sandbox_resources",
        sa.column("provisioning_status", sa.String),
        sa.column("device_auth_status", sa.String),
        sa.column("azure_sandbox_id", sa.String),
        sa.column("operation_type", sa.String),
        sa.column("lifecycle_status", sa.String),
        sa.column("user_error_message", sa.Text),
    )
    op.execute(
        resources.update()
        .where(
            resources.c.provisioning_status == "awaiting_delivery",
            resources.c.azure_sandbox_id.is_(None),
            resources.c.operation_type.is_(None),
            resources.c.lifecycle_status != "deleted",
        )
        .values(
            provisioning_status="awaiting_activation",
            device_auth_status="not_started",
            user_error_message=None,
        )
    )


def downgrade():
    op.drop_column("sandbox_resources", "device_code_expires_at")
    op.drop_column("sandbox_resources", "device_user_code_ciphertext")
    op.drop_column("sandbox_resources", "device_auth_status")
