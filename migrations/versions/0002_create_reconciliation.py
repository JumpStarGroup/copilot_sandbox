"""Persist candidate identity while reconciling an uncertain creation."""

from alembic import op
import sqlalchemy as sa


revision = "0002_create_reconciliation"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sandbox_resources", sa.Column("reconciliation_candidate_id", sa.String(255)))
    op.add_column("sandbox_resources", sa.Column("reconciliation_source_operation_id", sa.String(36)))


def downgrade():
    op.drop_column("sandbox_resources", "reconciliation_source_operation_id")
    op.drop_column("sandbox_resources", "reconciliation_candidate_id")
