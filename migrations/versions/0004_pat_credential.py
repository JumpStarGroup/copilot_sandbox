"""Track the Azure credential reference, never the PAT."""

from alembic import op
import sqlalchemy as sa

revision = "0004_pat_credential"
down_revision = "0003_device_activation"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sandbox_resources", sa.Column("pat_credential_name", sa.String(100)))


def downgrade():
    op.drop_column("sandbox_resources", "pat_credential_name")
