"""amoCRM and Meta (Instagram) lead sources

Revision ID: c9d4e7f6a8b0
Revises: b8c3d6e5f7a9
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c9d4e7f6a8b0"
down_revision = "b8c3d6e5f7a9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_accounts",
        sa.Column("provider", sa.String(32), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("secrets", sa.Text()),
        sa.Column("webhook_token", sa.String(64), nullable=False),
        sa.Column("events_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_event_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(300)),
        sa.Column("last_error_at", sa.DateTime(timezone=True)),
        sa.Column("updated_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("integration_accounts")
