"""Add ordered global conditional keepalive rules without rewriting history."""

import json
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0009_keepalive_rules"
down_revision = "0008_conditional_keepalive"
branch_labels = None
depends_on = None


def upgrade():
    table = op.create_table(
        "sandbox_keepalive_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        mysql_engine="InnoDB",
    )
    op.execute(table.insert().values(
        id=1, version=1, updated_at=datetime.now(timezone.utc),
        rules=sa.literal(json.dumps([
            {"host": "api.enterprise.githubcopilot.com", "enabled": True},
            {"host": "api.business.githubcopilot.com", "enabled": True},
            {"host": "telemetry.enterprise.githubcopilot.com", "enabled": False},
            {"host": "telemetry.business.githubcopilot.com", "enabled": False},
        ])),
    ))
    with op.batch_alter_table("sandbox_conditional_keepalives") as batch:
        batch.alter_column("last_matched_host", existing_type=sa.String(100),
                           type_=sa.String(253), existing_nullable=True)
    with op.batch_alter_table("sandbox_keepalive_attempts") as batch:
        batch.alter_column("matched_host", existing_type=sa.String(100),
                           type_=sa.String(253), existing_nullable=True)
        batch.add_column(sa.Column("rule_version", sa.Integer(), nullable=True))


def downgrade():
    raise RuntimeError("Keepalive rule history must be retained; use a reviewed recovery with dispatch disabled.")
