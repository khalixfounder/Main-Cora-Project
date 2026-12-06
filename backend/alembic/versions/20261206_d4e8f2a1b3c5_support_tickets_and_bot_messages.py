"""support tickets and bot conversation messages

Revision ID: d4e8f2a1b3c5
Revises: c3d9e1f0a2b4
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d4e8f2a1b3c5"
down_revision = "c3d9e1f0a2b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False, server_default="cora_bot"),
        sa.Column("conversation_id", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("contact_name", sa.String(200)),
        sa.Column("phone", sa.String(32), index=True),
        sa.Column("channel", sa.String(32)),
        sa.Column("problem", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("responsible_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("customer_id", sa.BigInteger(), sa.ForeignKey("customers.id", ondelete="SET NULL"), index=True),
        sa.Column("manager_name", sa.String(200)),
        sa.Column("conversation_url", sa.String(300)),
        sa.Column("extra", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("last_message_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_support_status_responsible", "support_tickets", ["status", "responsible_id"])
    op.create_table(
        "bot_messages",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("conversation_id", sa.String(64), nullable=False, index=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("digest", sa.String(32), nullable=False),
        sa.UniqueConstraint("conversation_id", "digest", name="uq_bot_messages_digest"),
    )


def downgrade() -> None:
    op.drop_table("bot_messages")
    op.drop_index("ix_support_status_responsible", table_name="support_tickets")
    op.drop_table("support_tickets")
