"""team chat: messages between employees

Revision ID: d6e1f4a5b7c8
Revises: c5d0e3f4a6b7
"""

import sqlalchemy as sa
from alembic import op

revision = "d6e1f4a5b7c8"
down_revision = "c5d0e3f4a6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_messages",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("sender_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recipient_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_staff_messages_pair", "staff_messages", ["sender_id", "recipient_id", "created_at"])
    op.create_index("ix_staff_messages_unread", "staff_messages", ["recipient_id", "read_at"])


def downgrade() -> None:
    op.drop_table("staff_messages")
