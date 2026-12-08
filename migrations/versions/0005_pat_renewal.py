"""Track PAT renewal outcomes without storing credential material."""

from alembic import op
import sqlalchemy as sa

revision = "0005_pat_renewal"
down_revision = "0004_pat_credential"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sandbox_resources", sa.Column("pat_activated_at", sa.DateTime(timezone=True)))
    op.add_column("sandbox_resources", sa.Column("pat_update_status", sa.String(20), nullable=False, server_default="not_started"))
    op.add_column("sandbox_resources", sa.Column("pat_verification_status", sa.String(20), nullable=False, server_default="not_run"))
    op.add_column("sandbox_resources", sa.Column("pat_updated_at", sa.DateTime(timezone=True)))
    op.add_column("sandbox_resources", sa.Column("pat_verified_at", sa.DateTime(timezone=True)))
    resources = sa.table(
        "sandbox_resources", sa.column("id"), sa.column("azure_sandbox_id"), sa.column("pat_credential_name"),
        sa.column("device_auth_status"), sa.column("pat_activated_at"),
    )
    events = sa.table(
        "audit_events", sa.column("target_type"), sa.column("target_id"), sa.column("action"), sa.column("created_at"),
    )
    activation = sa.select(sa.func.min(events.c.created_at)).where(
        events.c.target_type == "resource", events.c.target_id == resources.c.id,
        events.c.action == "host_initialization_finished",
    ).scalar_subquery()
    op.execute(resources.update().where(
        sa.func.length(sa.func.trim(resources.c.azure_sandbox_id)) > 0,
        sa.func.length(sa.func.trim(resources.c.pat_credential_name)) > 0,
        resources.c.device_auth_status == "pat_ready",
    ).values(pat_activated_at=activation))


def downgrade():
    for name in ("pat_verified_at", "pat_updated_at", "pat_verification_status", "pat_update_status", "pat_activated_at"):
        op.drop_column("sandbox_resources", name)
