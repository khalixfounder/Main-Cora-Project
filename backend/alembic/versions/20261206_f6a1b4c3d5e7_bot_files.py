"""photos, voice messages and files in bot conversations

Revision ID: f6a1b4c3d5e7
Revises: e5f9a3b2c4d6
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "f6a1b4c3d5e7"
down_revision = "e5f9a3b2c4d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bot_files",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("key", sa.String(32), nullable=False, unique=True),
        sa.Column("conversation_id", sa.String(64), nullable=False, index=True),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(200)),
        sa.Column("mime", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("path", sa.String(300), nullable=False),
        sa.Column("created_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("bot_messages", sa.Column("file_key", sa.String(32)))


def downgrade() -> None:
    op.drop_column("bot_messages", "file_key")
    op.drop_table("bot_files")
