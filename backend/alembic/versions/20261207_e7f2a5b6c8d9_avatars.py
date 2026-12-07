"""profile photos for chats, leads, installations and employees

Revision ID: e7f2a5b6c8d9
Revises: d6e1f4a5b7c8
"""

import sqlalchemy as sa
from alembic import op

revision = "e7f2a5b6c8d9"
down_revision = "d6e1f4a5b7c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "avatars",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("subject", sa.String(80), nullable=False, unique=True),
        sa.Column("file_key", sa.String(32), nullable=False),
        sa.Column("updated_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("avatars")
